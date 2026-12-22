from pydantic import BaseModel
from pypdf import PdfWriter

from tools.base import Tool, ToolError, read_pdf


class ReorderInput(BaseModel):
    file_id: str
    order: list[int]  # every page number once, in the new order


def run(store, data):
    reader = read_pdf(store, data.file_id)
    count = len(reader.pages)
    if sorted(data.order) != list(range(1, count + 1)):
        raise ToolError(
            f"The new order must include every page from 1 to {count} exactly once."
        )

    writer = PdfWriter()
    writer.append(reader, pages=[number - 1 for number in data.order])
    stem = store.path(data.file_id).stem
    return [store.save(writer, f"{stem} reordered.pdf")]


TOOL = Tool(
    name="reorder",
    description="Make a new PDF with the pages in a new order.",
    group="Pages",
    input_model=ReorderInput,
    run=run,
)
