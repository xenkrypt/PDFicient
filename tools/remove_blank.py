"""Finds likely blank pages, and removes the ones the user confirmed.

Finding and removing are separate on purpose: nothing is removed until the
user has seen the pages.
"""
from pydantic import BaseModel

from tools.base import Tool, ToolError, read_pdf, remove_pages


class RemoveBlankInput(BaseModel):
    file_id: str
    pages: list[int]  # the blank pages the user confirmed


def find_blank_pages(store, file_id):
    """Return the numbers of the pages that look blank. Changes nothing."""
    # Imported here so that loading the list of tools does not load Qt
    from core.blank_pages import looks_blank
    from core.pdf_file import PdfError, open_pdf

    reader = read_pdf(store, file_id)
    path = store.path(file_id)
    try:
        document = open_pdf(path)
    except PdfError as error:
        raise ToolError(f"{path.name}: {error}")
    try:
        return [
            number
            for number, page in enumerate(reader.pages, start=1)
            if not _has_notes(page) and looks_blank(document, number - 1)
        ]
    except Exception as error:
        raise ToolError(f"{path.name}: the pages could not be checked: {error}")
    finally:
        document.close()


def _has_notes(page):
    # Filled form fields and comments may not show when the page is drawn.
    # Links are ignored because they have nothing to see.
    notes = page.get("/Annots")
    if notes is None:
        return False
    return any(
        note.get_object().get("/Subtype") != "/Link" for note in notes.get_object()
    )


def run(store, data):
    reader = read_pdf(store, data.file_id)
    stem = store.path(data.file_id).stem
    return remove_pages(store, reader, data.pages, f"{stem} no blanks.pdf")


TOOL = Tool(
    name="remove_blank",
    description="Make a new PDF without the confirmed blank pages.",
    group="Pages",
    input_model=RemoveBlankInput,
    run=run,
)
