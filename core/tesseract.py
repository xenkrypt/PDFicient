"""Finds and runs the Tesseract program. No windows or buttons here."""
import csv
import io
import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

INSTALL_HELP = (
    "Tesseract was not found. It is the free program that reads text in scans.\n\n"
    "1. Download the Windows installer from\n"
    "   https://github.com/UB-Mannheim/tesseract/wiki\n"
    "2. Run it and keep the suggested folder.\n"
    "3. Restart PDFicient, or set the location under Scans > Tesseract location.\n\n"
    "All other tools work without it."
)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # no console flashing up
PAGE_TIMEOUT = 300  # seconds

location = ""  # chosen by the user; empty means look in the usual places


class TesseractError(Exception):
    """A message that can be shown to the user."""


def find():
    """Return the path of tesseract.exe, or None."""
    if location:
        # A chosen location is final, so a wrong one is noticed
        return location if Path(location).is_file() else None
    found = shutil.which("tesseract")
    if found:
        return found
    for variable, folder in (
        ("ProgramFiles", "Tesseract-OCR"),
        ("ProgramFiles(x86)", "Tesseract-OCR"),
        ("LOCALAPPDATA", "Programs/Tesseract-OCR"),
    ):
        base = os.environ.get(variable)
        if base and (Path(base) / folder / "tesseract.exe").is_file():
            return str(Path(base) / folder / "tesseract.exe")
    return None


def require():
    program = find()
    if program is None:
        raise TesseractError(INSTALL_HELP)
    return program


def languages():
    """The installed language codes, such as "eng"."""
    try:
        result = subprocess.run(
            [require(), "--list-langs"],
            capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW,
        )
    except (OSError, subprocess.SubprocessError):
        raise TesseractError("Tesseract could not be started. Check its location.")
    lines = (result.stdout or result.stderr).splitlines()
    # The first line is a heading; "osd" only finds which way up a page is
    codes = [line.strip() for line in lines[1:] if line.strip() not in ("", "osd")]
    if result.returncode or not codes:
        raise TesseractError("Tesseract has no languages installed.")
    return codes


@dataclass
class PageResult:
    text: str
    confidence: float  # average over the words, 0 to 100
    words: int
    layer: bytes  # a PDF page holding only invisible text


def read_page(image_path, language, dpi, job):
    """Read one picture. Stops Tesseract at once if the job is cancelled."""
    base = Path(image_path).with_suffix("")
    command = [
        require(), str(image_path), str(base), "-l", language, "--dpi", str(dpi),
        "-c", "textonly_pdf=1", "pdf", "tsv", "txt",
    ]
    try:
        with open(f"{base}.log", "wb") as log:
            process = subprocess.Popen(
                command, stdout=log, stderr=log, creationflags=NO_WINDOW
            )
    except OSError:
        raise TesseractError("Tesseract could not be started. Check its location.")

    deadline = time.monotonic() + PAGE_TIMEOUT
    try:
        while process.poll() is None:
            job.check()
            if time.monotonic() > deadline:
                raise TesseractError("Tesseract took too long on one page.")
            time.sleep(0.05)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
    if process.returncode:
        detail = Path(f"{base}.log").read_text(errors="replace").strip()
        raise TesseractError(f"Tesseract failed: {detail[-300:]}")

    text = Path(f"{base}.txt").read_text(encoding="utf-8")
    table = Path(f"{base}.tsv").read_text(encoding="utf-8")
    scores = [
        float(row["conf"])
        for row in csv.DictReader(
            io.StringIO(table), delimiter="\t", quoting=csv.QUOTE_NONE
        )
        if row["level"] == "5" and (row["text"] or "").strip()
    ]
    return PageResult(
        text=text.replace("\f", "").strip(),
        confidence=sum(scores) / len(scores) if scores else 0,
        words=len(scores),
        layer=Path(f"{base}.pdf").read_bytes(),
    )
