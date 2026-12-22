"""Opening PDF files. No windows or buttons here."""
from pathlib import Path

from PySide6.QtPdf import QPdfDocument


class PdfError(Exception):
    """A file that cannot be opened. The message is shown to the user."""


def open_pdf(path):
    """Return an open QPdfDocument, or raise PdfError saying why not."""
    path = Path(path)
    try:
        with path.open("rb") as file:
            start = file.read(1024)
    except FileNotFoundError:
        raise PdfError("The file was not found.")
    except OSError:
        raise PdfError("The file could not be read.")

    if b"%PDF-" not in start:
        raise PdfError("This is not a PDF file.")

    document = QPdfDocument()
    result = document.load(str(path))
    if result in (
        QPdfDocument.Error.IncorrectPassword,
        QPdfDocument.Error.UnsupportedSecurityScheme,
    ):
        raise PdfError("This PDF is password-protected.")
    if result != QPdfDocument.Error.None_ or document.pageCount() == 0:
        raise PdfError("This PDF is damaged and cannot be opened.")
    return document
