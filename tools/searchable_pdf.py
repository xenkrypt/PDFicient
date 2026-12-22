import io

from pydantic import BaseModel
from pypdf import PdfReader, PdfWriter

from tools.base import Results, Tool, ToolError, chosen_pages, read_pdf
from tools.detect_scans import find_scanned_pages


class SearchablePdfInput(BaseModel):
    file_id: str
    language: str = "eng"
    pages: str = "all"  # only the scanned pages among these are read


def run(store, data, job):
    from core.ocr import doubts, read_pages
    from core.overlay import lay_over
    from core.pdf_file import PdfError, open_pdf
    from core.tesseract import TesseractError

    reader = read_pdf(store, data.file_id)
    chosen = chosen_pages(data.pages, len(reader.pages))
    scanned = find_scanned_pages(store, data.file_id, job)
    numbers = [number for number in chosen if number in scanned]
    if not numbers:
        raise ToolError(
            "None of the chosen pages is a scan without text, so there is "
            "nothing to do."
        )

    path = store.path(data.file_id)
    writer = PdfWriter(clone_from=reader)
    try:
        document = open_pdf(path)
    except PdfError as error:
        raise ToolError(f"{path.name}: {error}")

    scores = {}
    try:
        for number, page in read_pages(document, numbers, data.language, job):
            scores[number] = (page.words, page.confidence)
            if page.words:
                # Only invisible text is added; the page itself is not redrawn
                layer = PdfReader(io.BytesIO(page.layer)).pages[0]
                lay_over(writer.pages[number - 1], layer)
    except (TesseractError, ValueError) as error:
        raise ToolError(str(error))
    finally:
        document.close()

    if not any(words for words, _ in scores.values()):
        raise ToolError("Nothing readable was found, so no file was made.")
    job.check()
    result = store.save(writer, f"{path.stem} searchable.pdf")
    return Results([result], doubts(scores))


TOOL = Tool(
    name="searchable_pdf",
    description="Add invisible, searchable text to the scanned pages of a PDF.",
    group="Scans",
    input_model=SearchablePdfInput,
    run=run,
    slow=True,
)
