import subprocess
import sys
from pathlib import Path

import pytest
from pypdf import PdfReader, PdfWriter

from core.file_store import FileStore
from tools.base import ToolError, run_tool
from tools.registry import TOOLS


@pytest.fixture
def store(tmp_path):
    return FileStore(tmp_path / "output")


def make_pdf(path, widths, **encryption):
    """A PDF whose pages can be told apart by their width."""
    writer = PdfWriter()
    for width in widths:
        writer.add_blank_page(width=width, height=200)
    if encryption:
        writer.encrypt(**encryption)
    writer.write(path)
    return path


def page_widths(path):
    return [round(page.mediabox.width) for page in PdfReader(path).pages]


def merge(store, *file_ids):
    return run_tool(TOOLS["merge"], store, {"file_ids": list(file_ids)})


def test_merge_keeps_the_given_order(store, tmp_path):
    a = store.add(make_pdf(tmp_path / "a.pdf", [101, 102]))
    b = store.add(make_pdf(tmp_path / "b.pdf", [201]))

    [result] = merge(store, b, a)

    assert page_widths(store.path(result)) == [201, 101, 102]


def test_merge_never_overwrites(store, tmp_path):
    original = make_pdf(tmp_path / "a.pdf", [101])
    before = original.read_bytes()
    a = store.add(original)

    [first] = merge(store, a, a)
    [second] = merge(store, a, a)

    assert store.path(first).name == "merged.pdf"
    assert store.path(second).name == "merged (2).pdf"
    assert original.read_bytes() == before


def test_merge_needs_two_files(store, tmp_path):
    a = store.add(make_pdf(tmp_path / "a.pdf", [101]))

    with pytest.raises(ToolError, match="at least two"):
        merge(store, a)


def test_unknown_file_id(store):
    with pytest.raises(ToolError, match="Unknown file"):
        merge(store, "nope", "nope")


def test_same_file_keeps_one_id(store, tmp_path):
    path = make_pdf(tmp_path / "a.pdf", [101])

    assert store.add(path) == store.add(path)


@pytest.mark.parametrize(
    "content, message",
    [(None, "not found"), (b"%PDF-1.7\ngarbage", "damaged")],
)
def test_bad_file_gives_clear_error_and_no_output(store, tmp_path, content, message):
    good = store.add(make_pdf(tmp_path / "good.pdf", [101]))
    bad_path = tmp_path / "bad.pdf"
    if content is not None:
        bad_path.write_bytes(content)
    bad = store.add(bad_path)

    with pytest.raises(ToolError, match=message):
        merge(store, good, bad)

    assert not list(store.output_folder.glob("*.pdf"))


def test_password_protected_file(store, tmp_path):
    locked = make_pdf(tmp_path / "locked.pdf", [101], user_password="secret")
    a = store.add(locked)

    with pytest.raises(ToolError, match="password"):
        merge(store, a, a)


def test_encrypted_without_password_still_works(store, tmp_path):
    protected = make_pdf(
        tmp_path / "protected.pdf",
        [101],
        user_password="",
        owner_password="owner",
        algorithm="AES-256",
    )
    a = store.add(protected)

    [result] = merge(store, a, a)

    assert page_widths(store.path(result)) == [101, 101]


@pytest.fixture
def ten_pages(store, tmp_path):
    """File ID of a 10-page PDF. Page N has width 100 + N."""
    return store.add(make_pdf(tmp_path / "ten.pdf", range(101, 111)))


def widths_of(store, file_ids):
    return [page_widths(store.path(file_id)) for file_id in file_ids]


def split(store, file_id, **options):
    return run_tool(TOOLS["split"], store, {"file_id": file_id, **options})


def extract(store, file_id, pages):
    return run_tool(TOOLS["extract"], store, {"file_id": file_id, "pages": pages})


def test_split_by_ranges(store, ten_pages):
    results = split(store, ten_pages, ranges="1-3, 7, 9-10")

    assert widths_of(store, results) == [[101, 102, 103], [107], [109, 110]]
    assert store.path(results[0]).name == "ten pages 1-3.pdf"
    assert store.path(results[1]).name == "ten page 7.pdf"


def test_split_every_n_pages(store, ten_pages):
    results = split(store, ten_pages, every=4)

    assert widths_of(store, results) == [
        [101, 102, 103, 104],
        [105, 106, 107, 108],
        [109, 110],
    ]


@pytest.mark.parametrize(
    "options",
    [{}, {"ranges": "1-2", "every": 2}, {"every": 0}, {"every": -1}],
)
def test_split_needs_one_valid_choice(store, ten_pages, options):
    with pytest.raises(ToolError):
        split(store, ten_pages, **options)


def test_extract_keeps_order_and_repeats(store, ten_pages):
    [result] = extract(store, ten_pages, "5,1,1,7-8")

    assert page_widths(store.path(result)) == [105, 101, 101, 107, 108]


@pytest.mark.parametrize(
    "pages, message",
    [
        ("0", "Page 0 does not exist"),
        ("11", "Page 11 does not exist"),
        ("8-12", "Page 12 does not exist"),
        ("8-5", "backwards"),
        ("two", "not a page number"),
        ("-3", "not a page number"),
        ("", "at least one"),
        (" , ", "at least one"),
    ],
)
def test_invalid_pages_create_nothing(store, ten_pages, pages, message):
    with pytest.raises(ToolError, match=message):
        extract(store, ten_pages, pages)

    assert not list(store.output_folder.glob("*.pdf"))


def test_split_with_one_bad_range_creates_nothing(store, ten_pages):
    with pytest.raises(ToolError, match="Page 11"):
        split(store, ten_pages, ranges="1-2,11")

    assert not list(store.output_folder.glob("*.pdf"))


def test_every_tool_is_described():
    for name, tool in TOOLS.items():
        assert tool.name == name
        assert tool.description and tool.group


def test_tools_do_not_load_ui_code():
    check = (
        "import sys, tools.registry;"
        "print([m for m in sys.modules if m.startswith(('PySide6', 'ui'))])"
    )
    project = Path(__file__).parent.parent
    output = subprocess.run(
        [sys.executable, "-c", check],
        cwd=project,
        capture_output=True,
        text=True,
        check=True,
    ).stdout

    assert output.strip() == "[]"
