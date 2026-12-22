from pydantic import BaseModel
from pypdf import PdfWriter

from tools.base import Tool, read_pdf

FIELDS = {"title": "/Title", "author": "/Author", "subject": "/Subject"}


class MetadataInput(BaseModel):
    file_id: str
    title: str = ""  # an empty value removes it
    author: str = ""
    subject: str = ""


def read_metadata(store, file_id):
    """Return the current title, author and subject."""
    info = read_pdf(store, file_id).metadata or {}
    return {name: str(info.get(key, "")) for name, key in FIELDS.items()}


def run(store, data):
    writer = PdfWriter(clone_from=read_pdf(store, data.file_id))
    info = dict(writer.metadata or {})
    for name, key in FIELDS.items():
        info.pop(key, None)
        if value := getattr(data, name).strip():
            info[key] = value
    writer.metadata = info
    # A second copy of these details would keep showing the old values
    writer.root_object.pop("/Metadata", None)
    stem = store.path(data.file_id).stem
    return [store.save(writer, f"{stem} details.pdf")]


TOOL = Tool(
    name="metadata",
    description="Change the title, author and subject of a PDF.",
    group="Edit",
    input_model=MetadataInput,
    run=run,
)
