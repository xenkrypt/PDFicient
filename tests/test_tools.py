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
