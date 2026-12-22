from typing import Literal

from pydantic import BaseModel, field_validator
from pypdf import PdfWriter

from tools.base import Tool, read_image

SIZES = {"a4": (595.28, 841.89), "letter": (612, 792)}  # points, upright
LARGEST = 14400  # the biggest page side a PDF allows


class ImagesToPdfInput(BaseModel):
    image_ids: list[str]  # one page each, in this order
    page_size: Literal["a4", "letter", "image"] = "a4"
    orientation: Literal["auto", "portrait", "landscape"] = "auto"

    @field_validator("image_ids")
    @classmethod
    def at_least_one(cls, value):
        if not value:
            raise ValueError("Add at least one image.")
        return value


def run(store, data):
    from PySide6.QtCore import QRectF

    from core.overlay import make_page

    writer = PdfWriter()
    for image_id in data.image_ids:
        image = read_image(store, image_id)
        if data.page_size == "image":
            # The picture's own size on paper; screenshots often say nothing
            dpi = image.dotsPerMeterX() * 0.0254
            if not 30 <= dpi <= 2400:
                dpi = 96
            width, height = image.width() * 72 / dpi, image.height() * 72 / dpi
            fit = min(1, LARGEST / max(width, height))
            width, height = max(3, width * fit), max(3, height * fit)
        else:
            width, height = SIZES[data.page_size]
            wide = image.width() > image.height()
            if data.orientation == "landscape" or (data.orientation == "auto" and wide):
                width, height = height, width

        def draw(painter, page_width, page_height, number):
            # As large as fits, centred, never stretched
            scale = min(page_width / image.width(), page_height / image.height())
            w, h = image.width() * scale, image.height() * scale
            box = QRectF((page_width - w) / 2, (page_height - h) / 2, w, h)
            painter.drawImage(box, image)

        writer.add_page(make_page(width, height, draw))
    stem = store.path(data.image_ids[0]).stem
    return [store.save(writer, f"{stem}.pdf")]


TOOL = Tool(
    name="images_to_pdf",
    description="Make a PDF with one picture on each page.",
    group="Convert",
    input_model=ImagesToPdfInput,
    run=run,
)
