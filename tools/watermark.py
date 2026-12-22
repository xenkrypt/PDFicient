from pydantic import BaseModel, Field, model_validator
from pypdf import PdfWriter

from tools.base import Position, Tool, chosen_pages, read_image, read_pdf


class WatermarkInput(BaseModel):
    file_id: str
    text: str = ""  # give either text or an image
    image_id: str = ""
    position: Position = "center"
    size: float = Field(60, ge=1, le=100)  # width, as % of the page width
    opacity: float = Field(30, ge=1, le=100)  # %
    angle: float = Field(45, ge=-360, le=360)  # degrees anticlockwise
    colour: str = Field("#808080", pattern=r"^#[0-9a-fA-F]{6}$")  # for text
    pages: str = "all"

    @model_validator(mode="after")
    def text_or_image(self):
        if bool(self.text.strip()) == bool(self.image_id):
            raise ValueError("Give either the watermark text or an image.")
        return self


def run(store, data):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor

    from core.overlay import (
        draw_turned,
        stamp,
        text_box,
        text_size_for_width,
    )

    reader = read_pdf(store, data.file_id)
    numbers = chosen_pages(data.pages, len(reader.pages))
    image = read_image(store, data.image_id) if data.image_id else None
    text = " ".join(data.text.split())  # a watermark is one line

    def draw(painter, page_width, page_height, page):
        painter.setOpacity(data.opacity / 100)
        width = page_width * data.size / 100
        if image is not None:
            height = width * image.height() / image.width()

            def paint(box):
                painter.drawImage(box, image)

        else:
            size = text_size_for_width(text, width)
            width, height = text_box(painter, text, size)
            painter.setPen(QColor(data.colour))

            def paint(box):
                # DontClip: rounding must not cut off the last letter
                flags = Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextDontClip
                painter.drawText(box, int(flags), text)

        draw_turned(
            painter, page_width, page_height,
            width, height, data.position, data.angle, paint,
        )

    writer = PdfWriter(clone_from=reader)
    stamp(writer, numbers, draw)
    stem = store.path(data.file_id).stem
    return [store.save(writer, f"{stem} watermark.pdf")]


TOOL = Tool(
    name="watermark",
    description="Lay see-through text or a picture over chosen pages.",
    group="Edit",
    input_model=WatermarkInput,
    run=run,
)
