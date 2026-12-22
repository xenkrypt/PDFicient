"""Draws PDF pages and reads them with Tesseract, one page at a time."""
import tempfile
from pathlib import Path

from core import tesseract
from core.render import page_image

DPI = 300
MOST_PIXELS = 40_000_000  # very large pages are read at a lower DPI
LOW_CONFIDENCE = 60


def read_pages(document, numbers, language, job):
    """Yield (page number, PageResult) for each chosen page (starting at 1)."""
    if language not in tesseract.languages():
        raise tesseract.TesseractError(
            f'The language "{language}" is not installed in Tesseract.'
        )
    with tempfile.TemporaryDirectory() as folder:
        for count, number in enumerate(numbers, start=1):
            job.step(count, len(numbers))
            points = document.pagePointSize(number - 1)
            inches = points.width() * points.height() / (72 * 72)
            dpi = min(DPI, int((MOST_PIXELS / inches) ** 0.5))
            picture = Path(folder) / "page.png"  # replaced for every page
            picture.write_bytes(page_image(document, number - 1, dpi, "PNG"))
            yield number, tesseract.read_page(picture, language, dpi, job)


def doubts(results):
    """A note about pages that could not be read well.

    "results" maps page numbers to (words found, confidence).
    """
    nothing = [n for n, (words, _) in results.items() if not words]
    unsure = [
        n for n, (words, score) in results.items() if words and score < LOW_CONFIDENCE
    ]
    notes = []
    for title, pages in (
        ("Nothing readable was found on", nothing),
        ("Confidence is low, so check the text on", unsure),
    ):
        if pages:
            word = "page" if len(pages) == 1 else "pages"
            notes.append(f"{title} {word} {', '.join(map(str, pages))}.")
    return "\n".join(notes)
