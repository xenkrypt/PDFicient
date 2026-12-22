from pydantic import BaseModel
from pypdf import PdfWriter

from core.page_ranges import parse_ranges
from tools.base import Tool, ToolError, read_pdf


class ExtractInput(BaseModel):
    file_id: str
    pages: str  # like "1,3,5-8", copied in this order


def run(store, data):
    reader = read_pdf(store, data.file_id)
    try:
        groups = parse_ranges(data.pages, len(reader.pages))
    except ValueError as error:
        raise ToolError(str(error))

    writer = PdfWriter()
    for group in groups:
        for number in group:
            writer.add_page(reader.pages[number - 1])
    stem = store.path(data.file_id).stem
    return [store.save(writer, f"{stem} extract.pdf")]


TOOL = Tool(
    name="extract",
    description="Copy chosen pages of a PDF into a new PDF, in the order given.",
    group="Pages",
    input_model=ExtractInput,
    run=run,
)
