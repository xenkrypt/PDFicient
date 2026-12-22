from typing import Literal

from pydantic import BaseModel, Field

from tools.base import Results, Tool, ToolError
from tools.images_to_pdf import SIZES


class TextToPdfInput(BaseModel):
    text: str = ""  # pasted text, or
    file_id: str = ""  # a .txt file
    page_size: Literal["a4", "letter"] = "a4"
    orientation: Literal["portrait", "landscape"] = "portrait"
    margin: float = Field(20, ge=0, le=60)  # millimetres
    font_size: float = Field(11, ge=6, le=72)


def _read_text(store, file_id):
    """Return the file's text and a warning if its encoding had to be guessed."""
    try:
        path = store.path(file_id)
    except KeyError:
        raise ToolError("Choose a text file.")
    if not path.is_file():
        raise ToolError(f"{path.name}: the file was not found.")
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", errors="replace"), ""
    if b"\x00" in raw:
        raise ToolError(f"{path.name}: this is not a text file.")
    try:
        return raw.decode("utf-8-sig"), ""
    except UnicodeDecodeError:
        warning = (
            "The file is not UTF-8, so it was read as Western European. "
            "Check that the characters look right."
        )
        return raw.decode("cp1252", errors="replace"), warning


def run(store, data):
    from core.text_pdf import text_to_pdf, unsupported_characters

    if data.file_id and data.text:
        raise ToolError("Give either pasted text or a file, not both.")
    if data.file_id:
        text, warning = _read_text(store, data.file_id)
        name = f"{store.path(data.file_id).stem}.pdf"
    else:
        text, warning, name = data.text, "", "text.pdf"
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not text.strip():
        raise ToolError("There is no text to put in the PDF.")

    width, height = SIZES[data.page_size]
    if data.orientation == "landscape":
        width, height = height, width
    margin = data.margin * 72 / 25.4
    notes = [warning] if warning else []
    if missing := unsupported_characters(text):
        listed = ", ".join(f"{c} (U+{ord(c):04X})" for c in missing[:20])
        more = f" and {len(missing) - 20} more" if len(missing) > 20 else ""
        notes.append(
            "No installed font can draw these characters, so they show as "
            f"boxes or gaps: {listed}{more}."
        )

    pdf = text_to_pdf(text, width, height, margin, data.font_size)
    return Results([store.save_bytes(pdf, name)], "\n".join(notes))


TOOL = Tool(
    name="text_to_pdf",
    description="Make a PDF from pasted text or a .txt file.",
    group="Convert",
    input_model=TextToPdfInput,
    run=run,
)
