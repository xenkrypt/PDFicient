from pydantic import BaseModel, field_validator
from pypdf import PdfWriter

from tools.base import Tool, check_pages, read_pdf


class RotateInput(BaseModel):
    file_id: str
    pages: list[int]  # page numbers to turn
    angle: int  # degrees clockwise

    @field_validator("angle")
    @classmethod
    def quarter_turns_only(cls, value):
        if value not in (90, 180, 270):
            raise ValueError("The angle must be 90, 180 or 270 degrees.")
        return value


def run(store, data):
    reader = read_pdf(store, data.file_id)
    numbers = check_pages(data.pages, len(reader.pages))

    writer = PdfWriter(clone_from=reader)  # keeps bookmarks and form fields
    for number in numbers:
        writer.pages[number - 1].rotate(data.angle)
    stem = store.path(data.file_id).stem
    return [store.save(writer, f"{stem} rotated.pdf")]


TOOL = Tool(
    name="rotate",
    description="Turn chosen pages of a PDF by 90, 180 or 270 degrees clockwise.",
    group="Pages",
    input_model=RotateInput,
    run=run,
)
