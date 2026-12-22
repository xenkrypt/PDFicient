"""Offers to run OCR before scanned pages are read. No UI code here."""
from core import tesseract
from core.page_ranges import parse_pages
from tools.base import Job, ToolError, read_pdf, run_tool
from tools.detect_scans import find_scanned_pages
from tools.registry import TOOLS


class StopJob(Job):
    """A tool's job that is cancelled by the chat's Stop button."""

    def __init__(self, stop, on_progress=None):
        super().__init__(on_progress)
        self.stop = stop

    def check(self):
        if self.stop.is_set():
            self.cancel()
        super().check()


def _listed(pages):
    word = "page" if len(pages) == 1 else "pages"
    numbers = ", ".join(map(str, pages[:30])) + ("..." if len(pages) > 30 else "")
    return f"{word} {numbers}"


class OcrOffer:
    """Remembers, until the app closes, what was answered for each file."""

    def __init__(self):
        self.declined = set()
        self.copies = {}  # a scanned file -> the searchable copy made of it

    def offer(self, store, file_id, stop, confirm, show, progress, choice="all"):
        """Return (the file ID to read, the path of a new file or None).

        confirm("ocr", file ID, pages) asks the user. show(text) tells them
        what is going on. Raises ToolError if the file cannot be read.
        """
        count = len(read_pdf(store, file_id).pages)
        path = store.path(file_id)
        key = (str(path), path.stat().st_mtime_ns)
        copy = self.copies.get(key)
        if copy is not None and copy.is_file():
            show(f"Reading {copy.name}, the copy made with OCR earlier.\n\n")
            return store.add(copy), None

        progress(f"Checking {path.name} for scanned pages...")
        scanned = find_scanned_pages(store, file_id, StopJob(stop))
        try:
            chosen = parse_pages(choice, count)
        except ValueError:
            return file_id, None  # the reader will say what is wrong
        if not set(scanned) & set(chosen):
            return file_id, None

        about = f"{path.name}: {_listed(scanned)} scanned, with no text to read."
        if tesseract.find() is None:
            show(f"{about} Reading them needs Tesseract: see Scans > Tesseract "
                 "location.\n\n")
            return file_id, None
        if key in self.declined:
            show(f"{about} You chose not to run OCR.\n\n")
            return file_id, None
        show(f"{about}\n")
        answer = confirm("ocr", file_id, scanned)
        if stop.is_set():
            return file_id, None
        if not answer:
            self.declined.add(key)
            show("OCR not run, so those pages are left out.\n\n")
            return file_id, None

        progress("Running OCR...")
        results = run_tool(
            TOOLS["searchable_pdf"], store, {"file_id": file_id}, StopJob(stop)
        )
        new_path = store.path(results[0])
        self.copies[key] = new_path
        note = f"{results.note}\n" if results.note else ""
        show(f"Ran OCR and made {new_path.name}.\n{note}\n")
        return results[0], new_path
