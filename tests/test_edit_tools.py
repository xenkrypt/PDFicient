"""Watermark, page numbers, add text, add image, metadata and compress."""
import random

import pytest
from pypdf import PdfReader, PdfWriter
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QApplication

from test_tools import store  # noqa: F401
from tools.base import ToolError, run_tool
from tools.metadata import read_metadata
from tools.registry import TOOLS

RED = "#ff0000"
# Width, height and rotation: upright, turned three ways, and another size
PAGES = [(400, 600, 0), (400, 600, 90), (400, 600, 180), (400, 600, 270), (900, 300, 0)]
SEEN = [(400, 600), (600, 400), (400, 600), (600, 400), (900, 300)]


@pytest.fixture(scope="session", autouse=True)
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def mixed(store, tmp_path):
    writer = PdfWriter()
    for width, height, turn in PAGES:
        page = writer.add_blank_page(width=width, height=height)
        if turn:
            page.rotate(turn)
    writer.write(tmp_path / "mixed.pdf")
    return store.add(tmp_path / "mixed.pdf")


@pytest.fixture
def red_square(store, tmp_path):
    image = QImage(200, 100, QImage.Format.Format_RGB32)
    image.fill(QColor(RED))
    assert image.save(str(tmp_path / "red.png"))
    return store.add(tmp_path / "red.png")


def call(store, name, file_id, **arguments):
    return run_tool(TOOLS[name], store, {"file_id": file_id, **arguments})


def marks(store, file_id):
    """For each page, the box of everything drawn, as fractions of the page.

    Returns None for an empty page. Measured on the page as it is seen.
    """
    document = QPdfDocument()
    document.load(str(store.path(file_id)))
    boxes = []
    for index in range(document.pageCount()):
        size = document.pagePointSize(index).toSize()
        image = QImage(size, QImage.Format.Format_RGB32)
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        painter.drawImage(0, 0, document.render(index, size))
        painter.end()
        dots = [
            (x, y)
            for y in range(0, size.height(), 2)
            for x in range(0, size.width(), 2)
            if image.pixelColor(x, y).lightness() < 250
        ]
        if not dots:
            boxes.append(None)
            continue
        xs, ys = zip(*dots)
        boxes.append(
            (
                min(xs) / size.width(), min(ys) / size.height(),
                max(xs) / size.width(), max(ys) / size.height(),
            )
        )
    document.close()
    return boxes


def seen_sizes(store, file_id):
    document = QPdfDocument()
    document.load(str(store.path(file_id)))
    sizes = [document.pagePointSize(i).toSize() for i in range(document.pageCount())]
    document.close()
    return [(size.width(), size.height()) for size in sizes]


def in_corner(box, position):
    left, top, right, bottom = box
    across = {"left": right < 0.5, "right": left > 0.5}
    down = {"top": bottom < 0.5, "bottom": top > 0.5}
    vertical, horizontal = position.split()
    return down[vertical] and across.get(horizontal, left < 0.5 < right)


@pytest.mark.parametrize(
    "position", ["top left", "top right", "bottom left", "bottom center"]
)
@pytest.mark.parametrize(
    "name, arguments",
    [
        ("add_text", {"text": "Hello", "font_size": 20}),
        ("page_numbers", {"font_size": 20}),
        ("add_image", {"width": 20}),
        ("watermark", {"text": "Draft", "size": 25, "angle": 0, "opacity": 100}),
    ],
)
def test_overlay_is_in_place_on_every_page(
    store, mixed, red_square, name, arguments, position
):
    if name == "add_image":
        arguments = {**arguments, "image_id": red_square}
    before = store.path(mixed).read_bytes()

    [result] = call(store, name, mixed, position=position, **arguments)

    boxes = marks(store, result)
    assert all(box and in_corner(box, position) for box in boxes), boxes
    assert seen_sizes(store, result) == SEEN
    assert store.path(mixed).read_bytes() == before


def test_only_chosen_pages_change(store, mixed):
    [result] = call(store, "add_text", mixed, text="Hi", pages="2,4-5")

    assert [box is not None for box in marks(store, result)] == [
        False, True, False, True, True,
    ]


def text_of(store, file_id):
    return [page.extract_text().strip() for page in PdfReader(store.path(file_id)).pages]


def test_page_numbers_format_and_start(store, mixed):
    [plain] = call(store, "page_numbers", mixed, start=5, pages="2-4")
    [long] = call(store, "page_numbers", mixed, style="page_of")

    assert text_of(store, plain) == ["", "5", "6", "7", ""]
    assert text_of(store, long)[0] == "Page 1 of 5"
    assert text_of(store, long)[4] == "Page 5 of 5"


def test_add_text_keeps_every_line_and_other_languages(store, mixed):
    text = "First line\nDeuxième ligne: café"

    [result] = call(store, "add_text", mixed, text=text, pages="1")

    assert "café" in text_of(store, result)[0]
    assert "First line" in text_of(store, result)[0]


def test_long_text_wraps_inside_the_page(store, mixed):
    [result] = call(store, "add_text", mixed, text="word " * 200, font_size=24)

    for left, top, right, bottom in marks(store, result):
        assert left > 0 and right < 1


def test_turned_image_watermark_is_centred(store, mixed, red_square):
    [result] = call(store, "watermark", mixed, image_id=red_square, size=40)

    for left, top, right, bottom in marks(store, result):
        assert abs((left + right) / 2 - 0.5) < 0.02
        assert abs((top + bottom) / 2 - 0.5) < 0.02


def test_image_keeps_its_proportions_unless_told_not_to(store, mixed, red_square):
    [kept] = call(store, "add_image", mixed, image_id=red_square, width=50)
    [free] = call(
        store, "add_image", mixed,
        image_id=red_square, width=50, height=50, keep_proportions=False,
    )

    def shape(file_id):  # width / height of the drawn box on page 1
        left, top, right, bottom = marks(store, file_id)[0]
        return (right - left) * 400 / ((bottom - top) * 600)

    assert shape(kept) == pytest.approx(2, rel=0.05)
    assert shape(free) == pytest.approx(200 / 300, rel=0.05)


@pytest.mark.parametrize(
    "name, arguments, message",
    [
        ("add_text", {"text": "  "}, "Type the text"),
        ("add_text", {"text": "a", "pages": "9"}, "Page 9 does not exist"),
        ("add_text", {"text": "a", "colour": "red"}, "Colour"),
        ("add_text", {"text": "a", "position": "above"}, "Position"),
        ("add_text", {"text": "a", "font_size": 0}, "Font size"),
        ("page_numbers", {"start": -1}, "Start"),
        ("page_numbers", {"style": "roman"}, "Style"),
        ("page_numbers", {"pages": "none"}, "not a page number"),
        ("watermark", {}, "either"),
        ("watermark", {"text": "a", "image_id": "file9"}, "either"),
        ("watermark", {"text": "a", "opacity": 0}, "Opacity"),
        ("watermark", {"text": "a", "size": 101}, "Size"),
        ("watermark", {"image_id": "nope"}, "Choose an image"),
        ("add_image", {"image_id": ""}, "Choose an image"),
        ("compress", {"level": "extreme"}, "Level"),
    ],
)
def test_invalid_input(store, mixed, name, arguments, message):
    with pytest.raises(ToolError, match=message):
        call(store, name, mixed, **arguments)

    assert not list(store.output_folder.glob("*.pdf"))


def test_a_file_that_is_not_an_image(store, mixed, tmp_path):
    (tmp_path / "fake.png").write_text("not a picture")

    with pytest.raises(ToolError, match="not an image"):
        call(store, "add_image", mixed, image_id=store.add(tmp_path / "fake.png"))


# Metadata

def test_metadata_is_changed_and_can_be_cleared(store, mixed):
    assert read_metadata(store, mixed) == {"title": "", "author": "", "subject": ""}

    [first] = call(store, "metadata", mixed, title="Report", author="Ana", subject="Q4")
    [second] = call(store, "metadata", first, title="Ünïcode título")

    assert read_metadata(store, first) == {
        "title": "Report", "author": "Ana", "subject": "Q4",
    }
    assert read_metadata(store, second) == {
        "title": "Ünïcode título", "author": "", "subject": "",
    }
    assert read_metadata(store, mixed)["title"] == ""


# Compress

def photo_pdf(path, pixels=1600):
    """A PDF holding one large, noisy (hard to pack) picture."""
    from core.overlay import stamp

    noise = random.Random(1).randbytes(pixels * pixels * 3)
    image = QImage(noise, pixels, pixels, pixels * 3, QImage.Format.Format_RGB888)
    writer = PdfWriter()
    writer.add_blank_page(width=400, height=400)
    stamp(writer, [1], lambda p, w, h, n: p.drawImage(p.window(), image.scaled(
        QSize(pixels, pixels))))
    writer.write(path)
    return path


def test_compress_makes_pictures_smaller(store, tmp_path):
    file_id = store.add(photo_pdf(tmp_path / "photo.pdf"))
    sizes = {}
    for level in ("low", "medium", "high"):
        [result] = call(store, "compress", file_id, level=level)
        sizes[level] = store.path(result).stat().st_size
        assert marks(store, result)[0]  # the picture is still there

    original = store.path(file_id).stat().st_size
    assert original > sizes["low"] > sizes["medium"] > sizes["high"]


def test_compress_makes_no_file_when_it_cannot_help(store, mixed):
    [first] = call(store, "compress", mixed) or [mixed]
    count = len(list(store.output_folder.glob("*.pdf")))

    assert call(store, "compress", first) == []
    assert len(list(store.output_folder.glob("*.pdf"))) == count
