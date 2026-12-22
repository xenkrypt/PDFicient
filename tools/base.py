"""What every tool has, and helpers the tools share. No UI code here."""
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError
from pypdf import PasswordType, PdfReader, PdfWriter

from core.page_ranges import parse_pages


# Where something can be placed on a page
Position = Literal[
    "top left", "top center", "top right",
    "middle left", "center", "middle right",
    "bottom left", "bottom center", "bottom right",
]


class ToolError(Exception):
    """Something the user should be told. The message is shown as it is."""


class Results(list):
    """New file IDs, plus something the user should be told about them."""

    def __init__(self, file_ids, note=""):
        super().__init__(file_ids)
        self.note = note


class Cancelled(ToolError):
    """The user stopped the tool."""


class Job:
    """Lets a slow tool report how far it is, and be told to stop."""

    def __init__(self, on_progress=None):
        self.on_progress = on_progress
        self.cancelled = False

    def cancel(self):
        self.cancelled = True

    def check(self):
        if self.cancelled:
            raise Cancelled("Cancelled. No file was made.")

    def step(self, number, total):
        """Call before working on page "number" of "total"."""
        self.check()
        if self.on_progress:
            self.on_progress(number, total)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    group: str
    input_model: type[BaseModel]
    run: Callable  # run(store, input) -> list of new file IDs
    slow: bool = False  # a slow tool is run(store, input, job)


def check_arguments(tool, arguments):
    """Return the tool's input as its model, or raise ToolError."""
    try:
        return tool.input_model(**arguments)
    except ValidationError as error:
        first = error.errors()[0]
        message = first["msg"].removeprefix("Value error, ")
        # Our own messages read well alone; Pydantic's need the field's name
        if first["type"] != "value_error" and first["loc"]:
            field = str(first["loc"][0]).replace("_", " ").capitalize()
            message = f"{field}: {message}"
        raise ToolError(message)


def run_tool(tool, store, arguments, job=None):
    """Check the input, run the tool and return the new file IDs."""
    data = check_arguments(tool, arguments)
    try:
        if tool.slow:
            return tool.run(store, data, job or Job())
        return tool.run(store, data)
    except ToolError:
        raise
    except OSError as error:
        raise ToolError(f"The file could not be saved: {error.strerror}.")
    except Exception as error:
        # A damaged PDF can fail anywhere inside pypdf
        raise ToolError(f"{tool.name} failed: {error}")


def check_folder(folder):
    """Return the folder to save in, or raise ToolError."""
    if not folder.strip() or not Path(folder).is_dir():
        raise ToolError("Choose a folder that exists to save in.")
    return Path(folder)


def read_pdf(store, file_id):
    """Open the PDF behind a file ID, or raise ToolError saying why not."""
    try:
        path = store.path(file_id)
    except KeyError:
        raise ToolError(f"Unknown file: {file_id}")
    if not path.is_file():
        raise ToolError(f"{path.name}: the file was not found.")

    damaged = f"{path.name}: this PDF is damaged and cannot be read."
    try:
        reader = PdfReader(path)
        # Many PDFs are encrypted but open with an empty password
        locked = (
            reader.is_encrypted
            and reader.decrypt("") == PasswordType.NOT_DECRYPTED
        )
        pages = 0 if locked else len(reader.pages)
    except Exception:
        raise ToolError(damaged)
    if locked:
        raise ToolError(f"{path.name}: this PDF is password-protected.")
    if pages == 0:
        raise ToolError(damaged)
    return reader


def chosen_pages(text, page_count):
    """Page numbers for "all" or "1,3,5-8", or raise ToolError."""
    try:
        return parse_pages(text, page_count)
    except ValueError as error:
        raise ToolError(str(error))


def check_pages(numbers, page_count):
    """Return the chosen page numbers in order, without repeats."""
    if not numbers:
        raise ToolError("Choose at least one page.")
    for number in numbers:
        if not 1 <= number <= page_count:
            raise ToolError(
                f"Page {number} does not exist. Pages go from 1 to {page_count}."
            )
    return sorted(set(numbers))


def remove_pages(store, reader, numbers, name):
    """Save the PDF without these pages and return the new file IDs."""
    count = len(reader.pages)
    gone = set(check_pages(numbers, count))
    if len(gone) == count:
        raise ToolError("You cannot remove every page.")
    writer = PdfWriter()
    writer.append(reader, pages=[i for i in range(count) if i + 1 not in gone])
    return [store.save(writer, name)]


def read_image(store, file_id):
    """Open the picture behind a file ID, or raise ToolError saying why not."""
    from core.overlay import load_image  # loads Qt only when needed

    try:
        path = store.path(file_id)
    except KeyError:
        raise ToolError("Choose an image.")
    image = load_image(path)
    if image is None:
        raise ToolError(f"{path.name}: this is not an image that can be read.")
    return image
