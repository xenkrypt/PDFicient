from pydantic import BaseModel, field_validator
from pypdf import PdfWriter

from tools.base import Tool, read_pdf


class MergeInput(BaseModel):
    file_ids: list[str]  # in the order they are joined

    @field_validator("file_ids")
    @classmethod
    def at_least_two(cls, value):
        if len(value) < 2:
            raise ValueError("Choose at least two PDFs to merge.")
        return value


def run(store, data):
    writer = PdfWriter()
    for file_id in data.file_ids:
        writer.append(read_pdf(store, file_id))
    return [store.save(writer, "merged.pdf")]


TOOL = Tool(
    name="merge",
    description="Join several PDFs into one new PDF, in the order given.",
    group="Pages",
    input_model=MergeInput,
    run=run,
)
