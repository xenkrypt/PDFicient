import unicodedata

from pydantic import BaseModel

from tools.base import Results, Tool, ToolError, check_folder, chosen_pages, read_pdf


class ExtractTextInput(BaseModel):
    file_id: str
    folder: str  # where the .txt file is saved
    pages: str = "all"


def is_usable(text):
    """False for empty pages and for pages that only give nonsense characters."""
    visible = [c for c in text if not c.isspace()]
    # Cn: unassigned, Co: private use, Cc: control. Fonts without a proper
    # character table give these instead of letters.
    broken = sum(
        c == "\ufffd" or unicodedata.category(c) in ("Cn", "Co", "Cc") for c in visible
    )
    return any(c.isalnum() for c in visible) and broken <= len(visible) * 0.3


def run(store, data):
    from core.pdf_file import PdfError, open_pdf
    from core.render import page_text

    count = len(read_pdf(store, data.file_id).pages)
    numbers = chosen_pages(data.pages, count)
    folder = check_folder(data.folder)
    path = store.path(data.file_id)
    try:
        document = open_pdf(path)
    except PdfError as error:
        raise ToolError(f"{path.name}: {error}")

    parts, unreadable = [], []
    try:
        for number in numbers:
            text = page_text(document, number - 1).strip()
            if not is_usable(text):
                unreadable.append(number)
                text = "[no usable text on this page]"
            parts.append(f"===== Page {number} =====\n{text}\n")
    finally:
        document.close()

    note = ""
    if unreadable:
        word = "Page" if len(unreadable) == 1 else "Pages"
        listed = ", ".join(map(str, unreadable))
        note = f"{word} with no usable text (they will need OCR later): {listed}"
    data_bytes = "\n".join(parts).encode("utf-8", errors="replace")
    return Results([store.save_bytes(data_bytes, f"{path.stem}.txt", folder)], note)


TOOL = Tool(
    name="extract_text",
    description="Save the text of a PDF to a .txt file, page by page.",
    group="Convert",
    input_model=ExtractTextInput,
    run=run,
)
