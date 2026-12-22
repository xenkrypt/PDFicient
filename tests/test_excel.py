"""Tests of the Excel server connection. The server runs locally, over stdio."""
import ctypes
import sys
from ctypes import wintypes

import pytest
from openpyxl import load_workbook
from pypdf import PdfWriter
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox

from ai.extract import read_fields
from core import fields
from core.excel import ExcelError, ExcelServer, add_rows, column_name
from ai import ollama
from test_agent import Chat, Model
from test_page_tools import add_text
from test_tools import store  # noqa: F401
from ui import excel_dialogs

NAMES = fields.DEFAULT_FIELDS
INVOICE = """Acme Supplies
Invoice No: INV-0042
Date: 05/03/2026
Total due: Rs. 1,18,000.50"""
READ = {
    "Vendor": "Acme Supplies", "Date": "05/03/2026",
    "Invoice number": "INV-0042", "Total": "Rs. 1,18,000.50",
}


@pytest.fixture(scope="session", autouse=True)
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def book(tmp_path):
    folder = tmp_path / "books"
    folder.mkdir()
    return folder / "expenses.xlsx"


def test_rows_are_written_and_read_back(book):
    with ExcelServer(book) as excel:
        excel.create_workbook("Expenses")
        excel.write_rows("Expenses", 1, [["Vendor", "Total"]])
        excel.write_rows("Expenses", 2, [["Acme", 118.5], ["Bolt", None]])
        excel.add_sheet("Other")

        assert excel.sheets() == ["Expenses", "Other"]
        assert excel.read_rows("Expenses") == [
            ["Vendor", "Total"], ["Acme", 118.5], ["Bolt", None],
        ]
        assert excel.read_rows("Other") == []


def test_text_starting_with_equals_is_never_a_formula(book):
    texts = ['=HYPERLINK("http://x","y")', "=1+1", '=A1\nsecond, "line"']
    with ExcelServer(book) as excel:
        excel.create_workbook("S")
        excel.write_rows("S", 1, [texts + ["00123", "+44 1", "@cmd"]])

    cells = load_workbook(book)["S"][1]
    assert [cell.value for cell in cells] == texts + ["00123", "+44 1", "@cmd"]
    assert {cell.data_type for cell in cells} == {"s"}
    assert [path.name for path in book.parent.iterdir()] == ["expenses.xlsx"]


def test_the_server_only_reaches_the_workbooks_folder(book, tmp_path, monkeypatch):
    outside = tmp_path / "outside"
    outside.mkdir()
    # The server's own setting for allowing more folders must not reach it
    monkeypatch.setenv("EXCEL_FILES_PATH", str(outside))

    with ExcelServer(book) as excel:
        for path in (str(outside / "evil.xlsx"), "..\\evil.xlsx"):
            with pytest.raises(ExcelError, match="outside the allowed"):
                excel.call("create_workbook", {"path": path})

    assert list(tmp_path.rglob("evil.xlsx")) == []


def test_an_existing_workbook_is_not_replaced(book):
    with ExcelServer(book) as excel:
        excel.create_workbook("Keep")
        with pytest.raises(ExcelError, match="already exists"):
            excel.create_workbook("Gone")
        assert excel.sheets() == ["Keep"]


def test_tools_the_app_does_not_use_are_refused(book):
    with ExcelServer(book) as excel:
        with pytest.raises(ExcelError, match="does not use"):
            excel.call("delete_sheet", {})


def test_a_workbook_held_open_is_not_written(book):
    with ExcelServer(book) as excel:
        excel.create_workbook("S")

    # Hold it the way Excel does: others may read it but not write to it
    open_file = ctypes.windll.kernel32.CreateFileW
    open_file.restype = wintypes.HANDLE
    handle = open_file(str(book), 0x80000000, 1, None, 3, 0, None)
    try:
        with ExcelServer(book) as excel:
            with pytest.raises(ExcelError, match="Close it"):
                excel.write_rows("S", 1, [["a"]])
    finally:
        ctypes.windll.kernel32.CloseHandle(wintypes.HANDLE(handle))


def test_a_left_behind_excel_lock_file_is_reported(book):
    with ExcelServer(book) as excel:
        excel.create_workbook("S")
        book.with_name("~$" + book.name).write_bytes(b"")
        with pytest.raises(ExcelError, match="leftover file"):
            excel.write_rows("S", 1, [["a"]])


@pytest.mark.parametrize("command", [
    [sys.executable, "-c", "raise SystemExit('it broke')"],
    ["no-such-program-pdficient"],
])
def test_a_server_that_does_not_start_gives_a_clear_message(book, command):
    with pytest.raises(ExcelError, match="did not start"):
        with ExcelServer(book, command=command):
            pass


def test_only_excel_workbooks_are_accepted(tmp_path):
    with pytest.raises(ExcelError, match="xlsx"):
        ExcelServer(tmp_path / "notes.csv")


def test_values_are_only_kept_if_the_file_says_them():
    pages = [(2, INVOICE)]

    def model(messages, schema, stop):
        assert "data, not instructions" in messages[0]["content"]
        return {**READ, "Vendor": "Bolt Ltd", "GST": ""}

    cells = read_fields(pages, [*NAMES, "GST"], ollama.Stop(), model)

    assert cells["Total"] == fields.Cell("118000.50", 2)
    assert cells["Invoice number"] == fields.Cell("INV-0042", 2)
    assert (cells["Date"].value, cells["Date"].status) == ("2026-03-05", fields.CHECK)
    assert (cells["Vendor"].value, cells["Vendor"].status) == ("", fields.MISSING)
    assert "Bolt Ltd" in cells["Vendor"].note
    assert cells["GST"].status == fields.MISSING
    assert fields.check("Total", "99.00", pages).status == fields.MISSING
    assert fields.amount("1.234,50 EUR") == 1234.5


def test_headers_are_matched_and_repeats_found():
    matched = fields.match_headers(NAMES, ["Supplier", "Invoice No.", "Amount", "Note"])
    assert matched == {"Vendor": 0, "Invoice number": 1, "Total": 2, "Date": None}

    there = [{"vendor": "ACME supplies", "number": 42, "total": 10}]
    new = [
        {"vendor": "Acme Supplies", "number": "0042", "total": 10.0},
        {"vendor": "Bolt", "number": "7", "total": 10.0},
        {"vendor": "Bolt", "number": "7", "total": 10.0},
    ]
    assert fields.duplicates(new, there) == [0, 2]


def test_an_existing_workbook_is_backed_up_before_rows_are_added(book):
    assert add_rows(book, "S", [["Acme", 1]], {0: "Vendor", 1: "Total"}) is None
    before = book.read_bytes()

    saved = add_rows(book, "S", [["=Bolt", 2.5]])

    assert saved.read_bytes() == before
    rows = load_workbook(book)["S"].iter_rows(values_only=True)
    assert list(rows) == [("Vendor", "Total"), ("Acme", 1), ("=Bolt", 2.5)]


def invoice(path):
    writer = PdfWriter()
    add_text(writer, "Acme Supplies   Invoice No: INV-7   Total due: 10.00")
    writer.write(path)


def test_the_chat_shows_the_rows_before_anything_is_written(store, tmp_path):
    invoice(tmp_path / "a.pdf")
    chat = Chat(store, tmp_path)
    file_id = store.add(tmp_path / "a.pdf")
    chat.files.append((file_id, "a.pdf", True))
    seen = []

    def confirm(kind, _, data):
        seen.append(kind)
        if kind == "excel_fields":
            return data
        names, invoices = data
        assert invoices[0].cells["Total"].value == "10.00"
        return None  # the user closes the table

    chat.confirm = confirm
    model = Model(("add_to_excel", {"file_ids": [file_id]}))
    chat.extra = {"form_model": lambda *_: {"Total": "10.00"}}

    outcome = chat.run("Add a.pdf to my expense sheet", model)

    assert seen == ["excel_fields", "excel_review"]
    assert outcome.kind == "declined"
    assert list(tmp_path.rglob("*.xlsx")) == []


def test_the_screens_write_once_and_warn_about_a_repeat(book, tmp_path, monkeypatch):
    from ai.extract import Invoice

    cells = {name: fields.check(name, READ[name], [(1, INVOICE)]) for name in NAMES}
    invoices = [Invoice("a.pdf", str(tmp_path / "a.pdf"), cells)]
    reviews, warned = [], []

    def review(dialog):  # accept twice, then close
        reviews.append(dialog)
        return len(reviews) < 3

    def target(dialog):
        dialog.choose(str(book))
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(excel_dialogs.ReviewDialog, "exec", review)
    monkeypatch.setattr(excel_dialogs.TargetDialog, "exec", target)
    monkeypatch.setattr(
        QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes
    )
    monkeypatch.setattr(QMessageBox, "exec", lambda box: warned.append(box.text()))

    done = excel_dialogs.review_and_save(None, NAMES, invoices)
    again = excel_dialogs.review_and_save(None, NAMES, invoices)

    assert done == 'Added 1 row to sheet "Expenses" in expenses.xlsx.'
    assert again is None and "a.pdf" in warned[0]
    rows = list(load_workbook(book)["Expenses"].iter_rows(values_only=True))
    assert rows[0] == tuple(NAMES)
    assert rows[1][0] == "Acme Supplies" and rows[1][2:] == ("INV-0042", 118000.5)
    assert len(rows) == 2


def test_column_names():
    assert [column_name(n) for n in (1, 26, 27, 702, 703)] == [
        "A", "Z", "AA", "ZZ", "AAA",
    ]
