from pydantic import BaseModel, model_validator
from pypdf import PdfWriter

from core.page_ranges import parse_ranges
from tools.base import Tool, ToolError, read_pdf


class SplitInput(BaseModel):
    file_id: str
    ranges: str = ""  # like "1-3,4-6": one new file for each part
    every: int | None = None  # or a new file every this many pages

    @model_validator(mode="after")
    def one_way_of_splitting(self):
        if bool(self.ranges.strip()) == (self.every is not None):
            raise ValueError("Give either page ranges or a number of pages.")
        if self.every is not None and self.every < 1:
            raise ValueError("The number of pages must be 1 or more.")
        return self


def run(store, data):
    reader = read_pdf(store, data.file_id)
    count = len(reader.pages)

    # All parts are worked out first, so a mistake creates no files
    if data.every is None:
        try:
            groups = parse_ranges(data.ranges, count)
        except ValueError as error:
            raise ToolError(str(error))
    else:
        pages = list(range(1, count + 1))
        groups = [pages[i : i + data.every] for i in range(0, count, data.every)]

    stem = store.path(data.file_id).stem
    results = []
    for group in groups:
        writer = PdfWriter()
        for number in group:
            writer.add_page(reader.pages[number - 1])
        first, last = group[0], group[-1]
        label = f"page {first}" if first == last else f"pages {first}-{last}"
        results.append(store.save(writer, f"{stem} {label}.pdf"))
    return results


TOOL = Tool(
    name="split",
    description="Cut a PDF into several new PDFs, by page ranges or every N pages.",
    group="Pages",
    input_model=SplitInput,
    run=run,
)
