"""What every tool has, and helpers the tools share. No UI code here."""
from collections.abc import Callable
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError
from pypdf import PasswordType, PdfReader, PdfWriter


class ToolError(Exception):
    """Something the user should be told. The message is shown as it is."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    group: str
    input_model: type[BaseModel]
    run: Callable  # run(store, input) -> list of new file IDs


def run_tool(tool, store, arguments):
    """Check the input, run the tool and return the new file IDs."""
    try:
        data = tool.input_model(**arguments)
    except ValidationError as error:
        message = error.errors()[0]["msg"].removeprefix("Value error, ")
        raise ToolError(message)

    try:
        return tool.run(store, data)
    except ToolError:
        raise
    except OSError as error:
        raise ToolError(f"The file could not be saved: {error.strerror}.")
    except Exception as error:
        # A damaged PDF can fail anywhere inside pypdf
        raise ToolError(f"{tool.name} failed: {error}")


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
