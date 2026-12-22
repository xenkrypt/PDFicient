import io
from typing import Literal

from pydantic import BaseModel
from pypdf import PdfWriter

from tools.base import Tool, read_pdf

# JPEG quality, and the longest side of a picture in pixels (None: keep size)
LEVELS = {"low": (85, None), "medium": (65, 2000), "high": (40, 1200)}


class CompressInput(BaseModel):
    file_id: str
    level: Literal["low", "medium", "high"] = "medium"


def run(store, data):
    """Return the new file, or no files if it would not be smaller."""
    from core.compress import shrink_images

    writer = PdfWriter(clone_from=read_pdf(store, data.file_id))
    shrink_images(writer, *LEVELS[data.level])
    for page in writer.pages:
        page.compress_content_streams(level=9)
    writer.compress_identical_objects()

    buffer = io.BytesIO()
    writer.write(buffer)
    path = store.path(data.file_id)
    if buffer.tell() >= path.stat().st_size:
        return []
    return [store.save_bytes(buffer.getvalue(), f"{path.stem} compressed.pdf")]


TOOL = Tool(
    name="compress",
    description="Make a PDF smaller. Higher levels lower the quality of pictures.",
    group="Edit",
    input_model=CompressInput,
    run=run,
)
