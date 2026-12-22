from typing import Literal

from pydantic import BaseModel, Field
from pypdf import PdfWriter

from tools.base import Position, Tool, chosen_pages, read_pdf


class PageNumbersInput(BaseModel):
    file_id: str
    position: Position = "bottom center"
    start: int = Field(1, ge=0)  # number given to the first chosen page
    style: Literal["number", "page_of"] = "number"  # "1" or "Page 1 of 10"
    font_size: float = Field(11, ge=4, le=200)
    pages: str = "all"


def run(store, data):
    from core.overlay import draw_text, stamp

    reader = read_pdf(store, data.file_id)
    numbers = chosen_pages(data.pages, len(reader.pages))
    # Chosen pages are counted one after another from the starting number
    labels = {page: data.start + index for index, page in enumerate(numbers)}
    last = data.start + len(numbers) - 1

    def draw(painter, width, height, page):
        text = str(labels[page])
        if data.style == "page_of":
            text = f"Page {text} of {last}"
        draw_text(
            painter, width, height, text, data.position, data.font_size, "#000000"
        )

    writer = PdfWriter(clone_from=reader)
    stamp(writer, numbers, draw, same_on_every_page=False)
    stem = store.path(data.file_id).stem
    return [store.save(writer, f"{stem} numbered.pdf")]


TOOL = Tool(
    name="page_numbers",
    description="Write page numbers on chosen pages of a PDF.",
    group="Edit",
    input_model=PageNumbersInput,
    run=run,
)
