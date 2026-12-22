"""Talks to the local Excel server (excel-mcp-server) over stdio. No UI code.

The server is started for one workbook, may only touch that workbook's folder,
and is closed again afterwards. Only the app calls it, never the model.
"""
import csv
import re
import shutil
import sys
import tempfile
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

SUFFIXES = (".xlsx", ".xlsm")
TIMEOUT = 60  # seconds to wait for one answer
AREAS = "workbooks,sheets,data,csv"  # the parts of the server switched on
# The only server tools this app ever calls
USED = {
    "describe_workbook", "describe_sheet", "read_range", "write_range",
    "create_workbook", "create_sheet", "import_csv",
}


class ExcelError(Exception):
    """Something the user should be told. The message is shown as it is."""


def check_not_open(path):
    """Raise ExcelError if the workbook cannot be written to right now."""
    path = Path(path)
    if not path.is_file():
        return
    lock = path.with_name("~$" + path.name)  # Excel makes this while it is open
    try:
        with path.open("r+b"):  # changes nothing
            pass
    except OSError:
        raise ExcelError(
            f"{path.name} is open in Excel or another program, or is read-only. "
            "Close it and try again."
        )
    if lock.exists():
        raise ExcelError(
            f"{path.name} seems to be open in Excel. Close it and try again. "
            f"If it is not open, delete the leftover file {lock.name}."
        )


class ExcelServer:
    """Use as: with ExcelServer(workbook) as excel: excel.sheets()"""

    def __init__(self, workbook, command=None):
        self.path = Path(workbook).resolve()
        if self.path.suffix.lower() not in SUFFIXES:
            raise ExcelError("Choose an Excel workbook (.xlsx or .xlsm).")
        if not self.path.parent.is_dir():
            raise ExcelError("Choose a folder that exists for the workbook.")
        # -I: nothing in the current folder can stand in for a real module
        self.command = command or [
            sys.executable, "-I", "-m", "excel_mcp", "stdio",
            "--allow-dir", str(self.path.parent), "--tools", AREAS,
        ]
        self._closers = []

    def __enter__(self):
        # Imported here, so that a broken install only stops the Excel features
        try:
            from anyio.from_thread import start_blocking_portal
            from mcp import Client, StdioServerParameters
            from mcp.client.stdio import stdio_client
        except ImportError as error:
            raise ExcelError(f"The Excel server is not installed: {error}")

        self._log = tempfile.TemporaryFile("w+", encoding="utf-8", errors="replace")
        try:
            # The server is given only a short list of safe environment
            # variables, so none of them can widen the folder it may use
            server = StdioServerParameters(
                command=self.command[0], args=self.command[1:]
            )
            portal = self._open(start_blocking_portal())
            client = Client(
                stdio_client(server, errlog=self._log),
                read_timeout_seconds=TIMEOUT,
            )
            self._client = self._open(portal.wrap_async_context_manager(client))
            self._portal = portal
        except Exception:
            reason = self._last_log_line()
            self._close()
            raise ExcelError(f"The Excel server did not start. {reason}".strip())
        return self

    def __exit__(self, *error):
        self._close()

    def _open(self, manager):
        value = manager.__enter__()
        self._closers.append(manager)
        return value

    def _close(self):
        while self._closers:
            try:
                self._closers.pop().__exit__(None, None, None)
            except Exception:
                pass  # a server that already stopped must not hide the real error
        self._log.close()

    def _last_log_line(self):
        self._log.seek(0)
        lines = self._log.read().strip().splitlines()
        return lines[-1][:300] if lines else ""

    def call(self, name, arguments):
        """Run one server tool and return its answer as a dictionary."""
        if name not in USED:
            raise ExcelError(f"The app does not use the Excel tool {name}.")
        try:
            result = self._portal.call(self._client.call_tool, name, arguments)
        except Exception:
            raise ExcelError("The Excel server stopped answering.")
        if result.is_error:
            text = " ".join(getattr(part, "text", "") for part in result.content)
            raise ExcelError("Excel: " + text.removeprefix(
                f"Error executing tool {name}: ").strip())
        return result.structured_content or {}

    def sheets(self):
        info = self.call("describe_workbook", {"path": str(self.path)})
        return [sheet["name"] for sheet in info["sheets"]]

    def tables(self, sheet):
        """Names of the Excel tables on a sheet."""
        answer = self.call("describe_sheet", {"path": str(self.path), "sheet": sheet})
        return [table["name"] for table in answer.get("tables", [])]

    def read_rows(self, sheet, mode="values"):
        """The sheet from cell A1 to its last used cell, as lists of values."""
        arguments = {
            "path": str(self.path), "sheet": sheet, "mode": mode, "max_cells": 10_000,
        }
        rows, column = [], 1
        while True:
            answer = self.call("read_range", arguments)
            values = answer.get("values", [])
            if not rows and values:  # the used area need not start at A1
                column, row = _first_cell(answer["range"])
                rows = [[] for _ in range(row - 1)]
            rows += [[None] * (column - 1) + line for line in values]
            if not answer.get("next_range"):
                break
            arguments["range"] = answer["next_range"]
        # The server drops empty cells at the end of a row; put them back
        width = max(map(len, rows), default=0)
        rows = [
            [None if v == "" else v for v in row] + [None] * (width - len(row))
            for row in rows
        ]
        while rows and all(value is None for value in rows[-1]):
            rows.pop()
        return rows

    def create_workbook(self, sheet):
        """Make a new workbook. A file that exists is never replaced."""
        self.call("create_workbook", {"path": str(self.path), "sheets": [sheet]})

    def add_sheet(self, sheet):
        self.call("create_sheet", {"path": str(self.path), "new_name": sheet})

    def write_rows(self, sheet, first_row, rows, first_column=1):
        """Write a block of rows. Text is never made a formula."""
        check_not_open(self.path)
        formulas = []  # (cell, text) for text that starts with "="
        safe = []
        for row_number, row in enumerate(rows, start=first_row):
            cells = []
            for column, value in enumerate(row, start=first_column):
                if value is None:
                    value = ""
                if isinstance(value, str) and value.startswith("="):
                    formulas.append((f"{column_name(column)}{row_number}", value))
                    value = ""
                cells.append(value)
            safe.append(cells)

        self.call("write_range", {
            "path": str(self.path), "sheet": sheet,
            "at": f"{column_name(first_column)}{first_row}", "rows": safe,
        })
        for cell, text in formulas:
            self._write_as_text(sheet, cell, text)

    def _write_as_text(self, sheet, cell, text):
        """The server's CSV import is its one way to store "=..." as text."""
        source = self.path.parent / f".pdficient-{uuid.uuid4().hex}.csv"
        try:
            with source.open("x", newline="", encoding="utf-8") as stream:
                csv.writer(stream).writerow([text])
            self.call("import_csv", {
                "path": str(self.path), "csv_path": str(source), "sheet": sheet,
                "at": cell, "delimiter": "comma", "encoding": "utf-8", "as_text": True,
            })
        finally:
            source.unlink(missing_ok=True)


def column_name(number):
    """1 is "A", 27 is "AA"."""
    name = ""
    while number:
        number, rest = divmod(number - 1, 26)
        name = chr(ord("A") + rest) + name
    return name


def _first_cell(text):
    """(column, row) of the top left corner of "B3:E7"."""
    letters, digits = re.match(r"\$?([A-Z]+)\$?(\d+)", text.split("!")[-1]).groups()
    column = 0
    for letter in letters:
        column = column * 26 + ord(letter) - ord("A") + 1
    return column, int(digits)


@dataclass
class Contents:
    """What a sheet holds now."""

    rows: list = field(default_factory=list)  # values
    tables: list = field(default_factory=list)
    has_totals: bool = False  # the bottom rows add things up


def sheet_names(workbook):
    with ExcelServer(workbook) as excel:
        return excel.sheets()


def read_sheet(workbook, sheet):
    """The Contents of a sheet. A workbook or sheet not made yet is empty."""
    if not Path(workbook).is_file():
        return Contents()
    with ExcelServer(workbook) as excel:
        if sheet not in excel.sheets():
            return Contents()
        rows = excel.read_rows(sheet)
        written = excel.read_rows(sheet, mode="formulas")
        totals = any(
            isinstance(v, str)
            and re.match(r"\s*(=\s*(sum|subtotal)\(|(grand\s+|sub)?total\b)", v, re.I)
            for row in written[1:][-3:]
            for v in row
        )
        return Contents(rows, excel.tables(sheet), totals)


def backup(path):
    """Copy the workbook beside itself. Nothing is ever overwritten."""
    path = Path(path)
    stamp = f"{datetime.now():%Y-%m-%d %H%M%S}"
    target = path.with_name(f"{path.stem} (backup {stamp}){path.suffix}")
    number = 1
    while target.exists():
        number += 1
        target = path.with_name(f"{path.stem} (backup {stamp} {number}){path.suffix}")
    try:
        with path.open("rb") as source, target.open("xb") as copy:
            shutil.copyfileobj(source, copy)
    except OSError as error:
        raise ExcelError(
            f"The backup could not be made, so nothing was written: {error.strerror}."
        )
    return target


def add_rows(workbook, sheet, rows, new_headers=None, header_row=0):
    """Add rows under what a sheet holds. Returns the backup's path, or None.

    "new_headers" is {column index: name} for headers to write first, on the
    row "header_row" (counted from 0). The workbook and the sheet are made if
    they do not exist. An existing workbook is backed up before anything else.
    """
    workbook = Path(workbook)
    check_not_open(workbook)
    saved = backup(workbook) if workbook.is_file() else None
    try:
        with ExcelServer(workbook) as excel:
            if saved is None:
                excel.create_workbook(sheet)
            elif sheet not in excel.sheets():
                excel.add_sheet(sheet)
            # Formulas count as content, so none is ever written over
            used = len(excel.read_rows(sheet, mode="formulas"))
            for column, name in sorted((new_headers or {}).items()):
                excel.write_rows(sheet, header_row + 1, [[name]], column + 1)
            first = max(used, header_row + 1 if new_headers else 0) + 1
            excel.write_rows(sheet, first, rows)
            _check_written(excel.read_rows(sheet)[first - 1:], rows)
    except ExcelError as error:
        if saved is None:
            raise
        raise ExcelError(f"{error}\nThe workbook as it was is in {saved.name}.")
    return saved


def _check_written(found, rows):
    """Raise unless every value can be read back."""
    for number, row in enumerate(rows):
        for column, value in enumerate(row):
            if value in (None, ""):
                continue
            try:
                got = found[number][column]
            except IndexError:
                got = None
            if isinstance(value, (int, float)):
                same = isinstance(got, (int, float)) and abs(got - value) < 1e-9
            else:  # line ends may be stored differently
                same = str(got).replace("\r", "") == value.replace("\r", "")
            if not same:
                raise ExcelError(
                    "The workbook was written, but reading it back gave something "
                    "else. Please check it."
                )
