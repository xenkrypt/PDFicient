"""Delete, reorder, rotate and remove blank pages."""
import random

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    NumberObject,
)
from PySide6.QtWidgets import QApplication

from test_tools import make_pdf, page_widths, store, ten_pages  # noqa: F401
from tools.base import ToolError, run_tool
from tools.registry import TOOLS
from tools.remove_blank import find_blank_pages


@pytest.fixture(scope="session", autouse=True)
def app():
    return QApplication.instance() or QApplication([])


def call(store, name, file_id, **arguments):
    return run_tool(TOOLS[name], store, {"file_id": file_id, **arguments})


def no_output(store):
    return not list(store.output_folder.glob("*.pdf"))


def original_unchanged(store, file_id, widths):
    return page_widths(store.path(file_id)) == list(widths)


# Delete

def test_delete_removes_chosen_pages(store, ten_pages):
    [result] = call(store, "delete", ten_pages, pages=[10, 1, 5, 5])

    assert page_widths(store.path(result)) == [102, 103, 104, 106, 107, 108, 109]
    assert store.path(result).name == "ten deleted.pdf"
    assert original_unchanged(store, ten_pages, range(101, 111))


@pytest.mark.parametrize(
    "pages, message",
    [
        (list(range(1, 11)), "every page"),
        ([], "at least one"),
        ([0], "Page 0 does not exist"),
        ([11], "Page 11 does not exist"),
    ],
)
def test_delete_invalid(store, ten_pages, pages, message):
    with pytest.raises(ToolError, match=message):
        call(store, "delete", ten_pages, pages=pages)

    assert no_output(store)


# Reorder

def test_reorder_applies_the_order(store, ten_pages):
    order = [10, 1, 9, 2, 8, 3, 7, 4, 6, 5]

    [result] = call(store, "reorder", ten_pages, order=order)

    assert page_widths(store.path(result)) == [100 + n for n in order]
    assert original_unchanged(store, ten_pages, range(101, 111))


@pytest.mark.parametrize(
    "order",
    [
        [],
        list(range(1, 10)),  # one missing
        [1] + list(range(1, 10)),  # one repeated
        list(range(1, 12)),  # one too many
        list(range(0, 10)),  # starts at 0
    ],
)
def test_reorder_invalid(store, ten_pages, order):
    with pytest.raises(ToolError, match="exactly once"):
        call(store, "reorder", ten_pages, order=order)

    assert no_output(store)


# Rotate

def rotations(path):
    return [page.rotation % 360 for page in PdfReader(path).pages]


@pytest.mark.parametrize("angle", [90, 180, 270])
def test_rotate_turns_only_chosen_pages(store, ten_pages, angle):
    [result] = call(store, "rotate", ten_pages, pages=[2, 4], angle=angle)

    assert rotations(store.path(result)) == [0, angle, 0, angle] + [0] * 6
    assert page_widths(store.path(result)) == list(range(101, 111))
    assert rotations(store.path(ten_pages)) == [0] * 10


def test_rotate_adds_to_an_existing_rotation(store, ten_pages):
    [once] = call(store, "rotate", ten_pages, pages=[1], angle=270)
    [twice] = call(store, "rotate", once, pages=[1], angle=180)

    assert rotations(store.path(twice))[0] == 90


@pytest.mark.parametrize(
    "pages, angle",
    [([1], 0), ([1], 45), ([1], 360), ([1], -90), ([], 90), ([11], 90)],
)
def test_rotate_invalid(store, ten_pages, pages, angle):
    with pytest.raises(ToolError):
        call(store, "rotate", ten_pages, pages=pages, angle=angle)

    assert no_output(store)


# Blank pages

def stream(data, **entries):
    result = DecodedStreamObject()
    result.set_data(data)
    for key, value in entries.items():
        result[NameObject(f"/{key}")] = value
    return result


def add_page(writer, content=b"", **resources):
    page = writer.add_blank_page(width=600, height=800)
    if content:
        page[NameObject("/Contents")] = writer._add_object(stream(content))
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject(f"/{key}"): value for key, value in resources.items()}
        )
    return page


def add_text(writer, text, size=12, x=72, y=700):
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    content = f"BT /F1 {size} Tf {x} {y} Td ({text}) Tj ET".encode()
    add_page(writer, content, Font=DictionaryObject({NameObject("/F1"): font}))


def add_scan(writer, paper=235, lines=0, ink=40, edge_shadow=False, dust=0):
    """A page that is only a picture, as a scanner makes it."""
    width, height = 1200, 1600
    noise = random.Random(1)
    pixels = bytearray(paper + noise.randint(-8, 8) for _ in range(width * height))
    for line in range(lines):  # short dashes, like words on a line
        for y in range(200 + line * 60, 208 + line * 60):
            for x in range(150, 700, 30):
                pixels[y * width + x : y * width + x + 18] = bytes([ink]) * 18
    if edge_shadow:
        for y in range(height):
            pixels[y * width : y * width + 12] = bytes([30]) * 12
    for _ in range(dust):
        pixels[noise.randrange(width * height)] = 0
    image = stream(
        bytes(pixels),
        Type=NameObject("/XObject"),
        Subtype=NameObject("/Image"),
        Width=NumberObject(width),
        Height=NumberObject(height),
        ColorSpace=NameObject("/DeviceGray"),
        BitsPerComponent=NumberObject(8),
    ).flate_encode()
    add_page(
        writer,
        b"q 600 0 0 800 0 0 cm /Im0 Do Q",
        XObject=DictionaryObject({NameObject("/Im0"): writer._add_object(image)}),
    )


def blanks_in(store, tmp_path, build):
    writer = PdfWriter()
    build(writer)
    writer.write(tmp_path / "test.pdf")
    return find_blank_pages(store, store.add(tmp_path / "test.pdf"))


@pytest.mark.parametrize(
    "build",
    [
        lambda w: add_page(w),
        lambda w: add_page(w, b"1 g 0 0 600 800 re f"),  # painted white
        lambda w: add_scan(w),
        lambda w: add_scan(w, edge_shadow=True, dust=10),
    ],
    ids=["empty", "white", "blank scan", "scan with shadow and dust"],
)
def test_blank_pages_are_found(store, tmp_path, build):
    assert blanks_in(store, tmp_path, build) == [1]


@pytest.mark.parametrize(
    "build",
    [
        lambda w: add_text(w, "Hello"),
        lambda w: add_text(w, "Signed", size=8, x=500, y=40),
        lambda w: add_page(w, b"0 0 0 RG 72 400 m 500 400 l S"),  # one line
        lambda w: add_page(w, b"0 g 0 0 600 800 re f"),  # all black
        lambda w: add_scan(w, lines=10),
        lambda w: add_scan(w, lines=1),
        lambda w: add_scan(w, lines=5, ink=175),  # faint pencil
        lambda w: add_scan(w, paper=200, lines=3, ink=120),  # grey paper
    ],
    ids=[
        "text", "small text", "line", "black", "scan", "one line scan",
        "faint scan", "grey paper scan",
    ],
)
def test_pages_with_content_are_not_blank(store, tmp_path, build):
    assert blanks_in(store, tmp_path, build) == []


def test_page_with_a_comment_is_not_blank(store, tmp_path):
    def build(writer):
        note = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Annot"),
                NameObject("/Subtype"): NameObject("/Text"),
                NameObject("/Rect"): ArrayObject([FloatObject(v) for v in (9, 9, 29, 29)]),
            }
        )
        add_page(writer)[NameObject("/Annots")] = ArrayObject([writer._add_object(note)])

    assert blanks_in(store, tmp_path, build) == []


def test_only_confirmed_blank_pages_are_removed(store, tmp_path):
    writer = PdfWriter()
    add_text(writer, "One")
    add_page(writer)
    add_scan(writer, lines=5)
    add_scan(writer)
    writer.write(tmp_path / "mixed.pdf")
    before = (tmp_path / "mixed.pdf").read_bytes()
    file_id = store.add(tmp_path / "mixed.pdf")

    assert find_blank_pages(store, file_id) == [2, 4]
    assert no_output(store)  # finding changes nothing

    [result] = call(store, "remove_blank", file_id, pages=[4])

    assert len(PdfReader(store.path(result)).pages) == 3
    assert (tmp_path / "mixed.pdf").read_bytes() == before


def test_remove_blank_refuses_every_page(store, tmp_path):
    file_id = store.add(make_pdf(tmp_path / "empty.pdf", [101, 102]))

    with pytest.raises(ToolError, match="every page"):
        call(store, "remove_blank", file_id, pages=find_blank_pages(store, file_id))

    assert no_output(store)
