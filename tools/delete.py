from pydantic import BaseModel

from tools.base import Tool, read_pdf, remove_pages


class DeleteInput(BaseModel):
    file_id: str
    pages: list[int]  # page numbers to remove


def run(store, data):
    reader = read_pdf(store, data.file_id)
    stem = store.path(data.file_id).stem
    return remove_pages(store, reader, data.pages, f"{stem} deleted.pdf")


TOOL = Tool(
    name="delete",
    description="Make a new PDF without the chosen pages.",
    group="Pages",
    input_model=DeleteInput,
    run=run,
)
