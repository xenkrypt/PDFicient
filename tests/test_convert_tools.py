"""PDF to images, images to PDF, text to PDF and extract text."""
import pytest
from pypdf import PdfReader, PdfWriter
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from test_edit_tools import seen_sizes, marks
from test_page_tools import add_page, add_scan, add_text
from test_tools import make_pdf, store  # noqa: F401
from tools.base import ToolError, run_tool
from tools.registry import TOOLS


@pytest.fixture(scope="session", autouse=True)
def app():
    return QApplication.instance() or QApplication([])


def call(store, name, **arguments):
    return run_tool(TOOLS[name], store, arguments)


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "saved").mkdir()
    return tmp_path / "saved"


def names(folder):
    return sorted(path.name for path in folder.iterdir())


def picture(store, path, width, height, colour="#c0392b"):
    image = QImage(width, height, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    assert image.save(str(path))
    return store.add(path)


# PDF to images

@pytest.fixture
def mixed(store, tmp_path):
    writer = PdfWriter()
    writer.add_blank_page(width=144, height=72)
    writer.add_blank_page(width=144, height=72).rotate(90)
    for _ in range(8):
        writer.add_blank_page(width=72, height=72)
    writer.write(tmp_path / "mix.pdf")
    return store.add(tmp_path / "mix.pdf")


@pytest.mark.parametrize("kind, ending", [("png", "png"), ("jpeg", "jpg")])
def test_pages_become_pictures_of_the_right_size(store, mixed, folder, kind, ending):
    call(store, "pdf_to_images", file_id=mixed, folder=str(folder),
         format=kind, dpi=100, pages="1-2,10")

    assert names(folder) == [
        f"mix page {n}.{ending}" for n in ("01", "02", "10")
    ]
    sizes = [QImage(str(folder / name)).size().toTuple() for name in names(folder)]
    assert sizes == [(200, 100), (100, 200), (100, 100)]  # page 2 is turned
    assert QImage(str(folder / names(folder)[0])).pixelColor(5, 5).lightness() > 250


def test_pictures_are_never_overwritten(store, mixed, folder):
    for _ in range(2):
        call(store, "pdf_to_images", file_id=mixed, folder=str(folder), pages="1")

    assert names(folder) == ["mix page 01 (2).png", "mix page 01.png"]


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({"dpi": 10}, "Dpi"),
        ({"dpi": 5000}, "Dpi"),
        ({"format": "gif"}, "Format"),
        ({"pages": "11"}, "Page 11 does not exist"),
        ({"folder": ""}, "folder"),
        ({"folder": "no/such/folder"}, "folder"),
    ],
)
def test_pdf_to_images_invalid(store, mixed, folder, arguments, message):
    arguments = {"file_id": mixed, "folder": str(folder), **arguments}

    with pytest.raises(ToolError, match=message):
        call(store, "pdf_to_images", **arguments)

    assert names(folder) == []


# Images to PDF

@pytest.fixture
def pictures(store, tmp_path):
    return [
        picture(store, tmp_path / "wide.png", 400, 200),
        picture(store, tmp_path / "tall.jpg", 100, 300),
    ]


def drawn_shape(store, file_id):
    """Width / height of what is drawn on each page."""
    sizes = seen_sizes(store, file_id)
    return [
        (right - left) * w / ((bottom - top) * h)
        for (left, top, right, bottom), (w, h) in zip(marks(store, file_id), sizes)
    ]


@pytest.mark.parametrize(
    "size, orientation, expected",
    [
        ("a4", "auto", [(842, 595), (595, 842)]),
        ("a4", "portrait", [(595, 842), (595, 842)]),
        ("letter", "landscape", [(792, 612), (792, 612)]),
    ],
)
def test_images_are_placed_without_stretching(
    store, pictures, size, orientation, expected
):
    [result] = call(store, "images_to_pdf", image_ids=pictures,
                    page_size=size, orientation=orientation)

    assert seen_sizes(store, result) == expected
    assert drawn_shape(store, result) == pytest.approx([2, 1 / 3], rel=0.03)


def test_image_sized_pages_and_order(store, pictures):
    [result] = call(store, "images_to_pdf", image_ids=pictures[::-1], page_size="image")

    first, second = seen_sizes(store, result)
    assert first[1] / first[0] == pytest.approx(3, rel=0.02)
    assert second[0] / second[1] == pytest.approx(2, rel=0.02)
    # The picture keeps all its pixels
    assert PdfReader(store.path(result)).pages[1].images is not None


def test_images_to_pdf_invalid(store, tmp_path):
    with pytest.raises(ToolError, match="at least one"):
        call(store, "images_to_pdf", image_ids=[])
    (tmp_path / "fake.png").write_text("no")
    with pytest.raises(ToolError, match="not an image"):
        call(store, "images_to_pdf", image_ids=[store.add(tmp_path / "fake.png")])

    assert not list(store.output_folder.glob("*.pdf"))


# Text to PDF

def text_of(store, file_id):
    return [page.extract_text() for page in PdfReader(store.path(file_id)).pages]


def test_long_text_wraps_and_breaks_into_pages(store):
    text = "\n".join(f"Line {n} " + "word " * 40 for n in range(100))

    result = call(store, "text_to_pdf", text=text)

    pages = text_of(store, result[0])
    assert len(pages) > 3
    assert "Line 0" in pages[0] and "Line 99" in pages[-1]
    for left, top, right, bottom in marks(store, result[0]):
        assert left > 0.05 and right < 0.95 and top > 0.04 and bottom < 0.96
    assert result.note == ""


def test_form_feed_starts_a_new_page(store):
    result = call(store, "text_to_pdf", text="one\ftwo")

    assert [page.strip() for page in text_of(store, result[0])] == ["one", "two"]


def test_text_file_and_other_languages(store, tmp_path):
    words = "café Ω Привет"
    (tmp_path / "note.txt").write_text(words, encoding="utf-8")

    result = call(store, "text_to_pdf", file_id=store.add(tmp_path / "note.txt"),
                  page_size="letter", orientation="landscape")

    assert store.path(result[0]).name == "note.pdf"
    assert seen_sizes(store, result[0]) == [(792, 612)]
    assert words in text_of(store, result[0])[0]
    assert result.note == ""


def test_unsupported_characters_are_named(store):
    # U+3FFFD is not a character in any language, so no font has it
    result = call(store, "text_to_pdf", text="ok \U0003fffd")

    assert "No installed font" in result.note and "U+3FFFD" in result.note


def test_old_encoding_is_reported(store, tmp_path):
    (tmp_path / "old.txt").write_bytes("café".encode("cp1252"))

    result = call(store, "text_to_pdf", file_id=store.add(tmp_path / "old.txt"))

    assert "not UTF-8" in result.note
    assert "café" in text_of(store, result[0])[0]


@pytest.mark.parametrize(
    "arguments, message",
    [
        ({}, "no text"),
        ({"text": "  \n "}, "no text"),
        ({"file_id": "nope"}, "Choose a text file"),
        ({"text": "a", "margin": 200}, "Margin"),
        ({"text": "a", "font_size": 1}, "Font size"),
    ],
)
def test_text_to_pdf_invalid(store, arguments, message):
    with pytest.raises(ToolError, match=message):
        call(store, "text_to_pdf", **arguments)


def test_binary_file_is_not_text(store, tmp_path):
    file_id = store.add(make_pdf(tmp_path / "a.pdf", [100]))
    (tmp_path / "b.txt").write_bytes(b"a\x00b")

    with pytest.raises(ToolError, match="not a text file"):
        call(store, "text_to_pdf", file_id=store.add(tmp_path / "b.txt"))


# Extract text

def test_text_is_extracted_with_page_markers(store, tmp_path, folder):
    writer = PdfWriter()
    add_text(writer, "Alpha")
    add_page(writer)
    add_scan(writer, lines=3)
    add_text(writer, "Delta")
    writer.write(tmp_path / "doc.pdf")

    result = call(store, "extract_text", file_id=store.add(tmp_path / "doc.pdf"),
                  folder=str(folder))

    saved = (folder / "doc.txt").read_text(encoding="utf-8")
    assert saved.index("===== Page 1 =====\nAlpha") < saved.index("===== Page 4 =====\nDelta")
    assert "===== Page 2 =====\n[no usable text" in saved
    assert result.note.endswith(": 2, 3")


def test_extract_text_invalid(store, mixed, folder):
    with pytest.raises(ToolError, match="Page 99"):
        call(store, "extract_text", file_id=mixed, folder=str(folder), pages="99")
    with pytest.raises(ToolError, match="folder"):
        call(store, "extract_text", file_id=mixed, folder="")

    assert names(folder) == []
