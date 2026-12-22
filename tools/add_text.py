from pydantic import BaseModel, Field, field_validator
from pypdf import PdfWriter

from tools.base import Position, Tool, chosen_pages, read_pdf


class AddTextInput(BaseModel):
    file_id: str
    text: str
    position: Position = "top left"
    font_size: float = Field(12, ge=4, le=200)
    colour: str = Field("#000000", pattern=r"^#[0-9a-fA-F]{6}$")
    pages: str = "all"

    @field_validator("text")
    @classmethod
    def not_empty(cls, value):
        if not value.strip():
            raise ValueError("Type the text to add.")
        return value


def run(store, data):
    from core.overlay import draw_text, stamp

    reader = read_pdf(store, data.file_id)
    numbers = chosen_pages(data.pages, len(reader.pages))

    def draw(painter, width, height, page):
        draw_text(
            painter, width, height,
            data.text, data.position, data.font_size, data.colour,
        )

    writer = PdfWriter(clone_from=reader)
    stamp(writer, numbers, draw)
    stem = store.path(data.file_id).stem
    return [store.save(writer, f"{stem} text.pdf")]


TOOL = Tool(
    name="add_text",
    description="Add new text on top of chosen pages. Existing text is not edited.",
    group="Edit",
    input_model=AddTextInput,
    run=run,
)
