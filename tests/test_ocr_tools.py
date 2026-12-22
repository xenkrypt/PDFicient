"""Detecting scans, OCR and searchable PDFs."""
import pytest
from pypdf import PdfReader, PdfWriter
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QTransform
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QApplication

from core import tesseract
from core.overlay import make_page
from core.render import page_image
from test_page_tools import add_text
from test_tools import store  # noqa: F401
from tools.base import Cancelled, Job, ToolError, run_tool
from tools.registry import TOOLS

needs_tesseract = pytest.mark.skipif(
    tesseract.find() is None,
    reason="Tesseract is not installed, so OCR cannot be tested.",
)


@pytest.fixture(scope="session", autouse=True)
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "saved").mkdir()
    return tmp_path / "saved"


def call(store, name, job=None, **arguments):
    return run_tool(TOOLS[name], store, arguments, job)


def scan_image(words):
    """A grey picture of typed words near the top left, like a scan."""
    image = QImage(1240, 1754, QImage.Format.Format_Grayscale8)  # A4 at 150 DPI
    image.fill(QColor(240, 240, 240))
    painter = QPainter(image)
    font = QFont("Arial")
    font.setPixelSize(70)
    painter.setFont(font)
    painter.setPen(Qt.GlobalColor.black)
    for line, text in enumerate(words):
        painter.drawText(100, 200 + line * 110, text)
    painter.end()
    return image


def add_scan_of(writer, words, turn=0):
    """A scanned page. With "turn", it is stored sideways and rotated back."""
    image = scan_image(words).transformed(QTransform().rotate(-turn))
    width, height = image.width() * 72 / 150, image.height() * 72 / 150
    page = make_page(
        width, height, lambda p, w, h, n: p.drawImage(p.window(), image)
    )
    added = writer.add_page(page)
    if turn:
        added.rotate(turn)


def save(store, tmp_path, writer, name="scan.pdf"):
    writer.write(tmp_path / name)
    return store.add(tmp_path / name)


@pytest.fixture
def mixed(store, tmp_path):
    """Page 1 has real text, pages 2 and 3 are scans, page 4 is empty."""
    writer = PdfWriter()
    add_text(writer, "This page already has real typed text on it")
    add_scan_of(writer, ["Elephant parade", "Invoice number 48213"])
    add_scan_of(writer, ["Purple giraffe"])
    writer.add_blank_page(width=595, height=842)
    return save(store, tmp_path, writer, "mixed.pdf")


def open_document(store, file_id):
    document = QPdfDocument()
    document.load(str(store.path(file_id)))
    return document


def text_on(store, file_id, index):
    document = open_document(store, file_id)
    text = document.getAllText(index).text()
    document.close()
    return text


def test_scanned_pages_are_listed(store, mixed):
    result = call(store, "detect_scans", file_id=mixed)

    assert result == [] and result.note == "Scanned pages: 2, 3"


def test_no_scans_in_a_typed_file(store, tmp_path):
    writer = PdfWriter()
    add_text(writer, "Hi")  # little text, but no picture
    file_id = save(store, tmp_path, writer)

    assert call(store, "detect_scans", file_id=file_id).note == "No scanned pages found."


def test_missing_tesseract_is_explained_and_other_tools_work(
    store, mixed, folder, monkeypatch
):
    monkeypatch.setattr(tesseract, "location", str(folder / "no-such.exe"))

    with pytest.raises(ToolError, match="Tesseract was not found"):
        call(store, "searchable_pdf", file_id=mixed)
    with pytest.raises(ToolError, match="Tesseract was not found"):
        call(store, "run_ocr", file_id=mixed, folder=str(folder))

    assert call(store, "extract", file_id=mixed, pages="1")


@needs_tesseract
def test_ocr_saves_text_page_by_page(store, mixed, folder):
    seen = []
    result = call(
        store, "run_ocr", job=Job(lambda *step: seen.append(step)),
        file_id=mixed, folder=str(folder), pages="2-4",
    )

    text = (folder / "mixed ocr.txt").read_text(encoding="utf-8")
    assert "===== Page 2 =====\nElephant parade" in text
    assert "48213" in text and "Purple giraffe" in text
    assert "===== Page 4 =====\n[nothing readable" in text
    assert result.note == "Nothing readable was found on page 4."
    assert seen == [(1, 3), (2, 3), (3, 3)]


@needs_tesseract
def test_searchable_pdf_adds_text_only_to_scans(store, mixed):
    original = store.path(mixed).read_bytes()

    [result] = call(store, "searchable_pdf", file_id=mixed)

    assert "Elephant" in text_on(store, result, 1) and "48213" in text_on(store, result, 1)
    assert "giraffe" in text_on(store, result, 2)
    assert text_on(store, result, 0) == text_on(store, mixed, 0)
    assert text_on(store, result, 3) == ""
    assert store.path(mixed).read_bytes() == original

    # The new text is invisible: every page looks exactly as before
    before, after = open_document(store, mixed), open_document(store, result)
    for index in range(4):
        assert page_image(before, index, 80, "PNG") == page_image(after, index, 80, "PNG")
    before.close()
    after.close()


@needs_tesseract
@pytest.mark.parametrize("turn", [0, 90, 180, 270])
def test_text_lines_up_on_rotated_pages(store, tmp_path, turn):
    writer = PdfWriter()
    add_scan_of(writer, ["Elephant parade"], turn)
    file_id = save(store, tmp_path, writer)

    [result] = call(store, "searchable_pdf", file_id=file_id)

    document = open_document(store, result)
    selection = document.getAllText(0)
    assert "Elephant parade" in selection.text()
    box = selection.boundingRectangle()
    size = document.pagePointSize(0)
    document.close()
    # The words were drawn from x=100 to about 640, baseline 200, of 1240 x 1754
    assert box.left() / size.width() == pytest.approx(100 / 1240, abs=0.03)
    assert box.right() / size.width() == pytest.approx(630 / 1240, abs=0.08)
    assert box.center().y() / size.height() == pytest.approx(180 / 1754, abs=0.03)


@needs_tesseract
def test_cancelling_leaves_no_file(store, mixed, folder):
    for name, extra in (("run_ocr", {"folder": str(folder)}), ("searchable_pdf", {})):
        job = Job()
        job.on_progress = lambda number, total: number == 2 and job.cancel()

        with pytest.raises(Cancelled):
            call(store, name, job=job, file_id=mixed, **extra)

    assert not list(folder.iterdir())
    assert not list(store.output_folder.glob("*"))


@needs_tesseract
@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"language": "xyz"}, "not installed"),
        ({"pages": "9"}, "Page 9 does not exist"),
        ({"pages": "1"}, "nothing to do"),
    ],
)
def test_searchable_pdf_invalid(store, mixed, arguments, message):
    with pytest.raises(ToolError, match=message):
        call(store, "searchable_pdf", file_id=mixed, **arguments)

    assert not list(store.output_folder.glob("*.pdf"))
