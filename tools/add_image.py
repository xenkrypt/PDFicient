from pydantic import BaseModel, Field
from pypdf import PdfWriter

from tools.base import Position, Tool, chosen_pages, read_image, read_pdf


class AddImageInput(BaseModel):
    file_id: str
    image_id: str
    position: Position = "bottom right"
    width: float = Field(30, ge=1, le=100)  # as % of the page width
    keep_proportions: bool = True
    height: float = Field(20, ge=1, le=100)  # % of page height, if not keeping
    pages: str = "all"


def run(store, data):
    from PySide6.QtCore import QRectF

    from core.overlay import place, stamp

    reader = read_pdf(store, data.file_id)
    numbers = chosen_pages(data.pages, len(reader.pages))
    image = read_image(store, data.image_id)

    def draw(painter, page_width, page_height, page):
        width = page_width * data.width / 100
        if data.keep_proportions:
            height = width * image.height() / image.width()
            # A tall picture is made smaller so that all of it stays on the page
            fit = min(1, page_height / height)
            width, height = width * fit, height * fit
        else:
            height = page_height * data.height / 100
        x, y = place(width, height, page_width, page_height, data.position)
        painter.drawImage(QRectF(x, y, width, height), image)

    writer = PdfWriter(clone_from=reader)
    stamp(writer, numbers, draw)
    stem = store.path(data.file_id).stem
    return [store.save(writer, f"{stem} image.pdf")]


TOOL = Tool(
    name="add_image",
    description="Put a picture on top of chosen pages.",
    group="Edit",
    input_model=AddImageInput,
    run=run,
)
