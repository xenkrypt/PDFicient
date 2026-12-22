from pydantic import BaseModel

from tools.base import (
    Results, Tool, ToolError, check_folder, chosen_pages, read_pdf,
)


class RunOcrInput(BaseModel):
    file_id: str
    folder: str  # where the .txt file is saved
    language: str = "eng"
    pages: str = "all"


def run(store, data, job):
    from core.ocr import LOW_CONFIDENCE, doubts, read_pages
    from core.pdf_file import PdfError, open_pdf
    from core.tesseract import TesseractError

    count = len(read_pdf(store, data.file_id).pages)
    numbers = chosen_pages(data.pages, count)
    folder = check_folder(data.folder)
    path = store.path(data.file_id)
    try:
        document = open_pdf(path)
    except PdfError as error:
        raise ToolError(f"{path.name}: {error}")

    parts, scores = [], {}
    try:
        for number, page in read_pages(document, numbers, data.language, job):
            scores[number] = (page.words, page.confidence)
            text = page.text
            if not page.words:
                text = "[nothing readable was found on this page]"
            elif page.confidence < LOW_CONFIDENCE:
                text = f"[low confidence: {page.confidence:.0f}%]\n{text}"
            parts.append(f"===== Page {number} =====\n{text}\n")
    except (TesseractError, ValueError) as error:
        raise ToolError(str(error))
    finally:
        document.close()

    job.check()
    saved = store.save_bytes(
        "\n".join(parts).encode("utf-8"), f"{path.stem} ocr.txt", folder
    )
    return Results([saved], doubts(scores))


TOOL = Tool(
    name="run_ocr",
    description="Read pages with OCR and save the text to a .txt file.",
    group="Scans",
    input_model=RunOcrInput,
    run=run,
    slow=True,
)
