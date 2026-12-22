from pydantic import BaseModel

from tools.base import Results, Tool, ToolError, read_pdf
from tools.extract_text import is_usable

FEW_LETTERS = 20  # a scan with only a stamped page number still counts


class DetectScansInput(BaseModel):
    file_id: str


def _has_image(resources, seen):
    """True if there is a picture, also inside grouped objects."""
    if resources is None:
        return False
    objects = resources.get_object().get("/XObject")
    if objects is None:
        return False
    for reference in objects.get_object().values():
        item = reference.get_object()
        if id(item) in seen:
            continue
        seen.add(id(item))
        if item.get("/Subtype") == "/Image":
            return True
        if _has_image(item.get("/Resources"), seen):
            return True
    return False


def find_scanned_pages(store, file_id, job):
    """Numbers of the pages with a picture but little or no usable text."""
    from core.pdf_file import PdfError, open_pdf
    from core.render import page_text

    reader = read_pdf(store, file_id)
    path = store.path(file_id)
    try:
        document = open_pdf(path)
    except PdfError as error:
        raise ToolError(f"{path.name}: {error}")
    found = []
    try:
        for number, page in enumerate(reader.pages, start=1):
            job.step(number, len(reader.pages))
            if not _has_image(page.get("/Resources"), set()):
                continue
            text = page_text(document, number - 1)
            letters = sum(c.isalnum() for c in text)
            if letters < FEW_LETTERS or not is_usable(text):
                found.append(number)
    finally:
        document.close()
    return found


def run(store, data, job):
    pages = find_scanned_pages(store, data.file_id, job)
    if pages:
        word = "Scanned page" if len(pages) == 1 else "Scanned pages"
        note = f"{word}: {', '.join(map(str, pages))}"
    else:
        note = "No scanned pages found."
    return Results([], note)  # looking makes no new file


TOOL = Tool(
    name="detect_scans",
    description="List the pages that are scans without usable text.",
    group="Scans",
    input_model=DetectScansInput,
    run=run,
    slow=True,
)
