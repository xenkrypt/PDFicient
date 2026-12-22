from pydantic import BaseModel, model_validator

from tools.base import Results, Tool, ToolError, read_pdf
from tools.extract_text import is_usable

MOST_CHANGES = 50  # listed one by one
LONGEST = 400  # letters shown for one side of a change


class CompareInput(BaseModel):
    file_id: str  # the older file
    other_id: str  # the newer file

    @model_validator(mode="after")
    def two_files(self):
        if self.file_id == self.other_id:
            raise ValueError("Choose two different PDFs to compare.")
        return self


def _pages(store, file_id, job):
    """Return ([(page number, text)], [pages without usable text])."""
    from core.pdf_file import PdfError, open_pdf
    from core.render import page_text

    read_pdf(store, file_id)
    path = store.path(file_id)
    try:
        document = open_pdf(path)
    except PdfError as error:
        raise ToolError(f"{path.name}: {error}")
    pages, unreadable = [], []
    try:
        for index in range(document.pageCount()):
            job.step(index + 1, document.pageCount())
            text = page_text(document, index)
            if is_usable(text):
                pages.append((index + 1, text))
            else:
                unreadable.append(index + 1)
    finally:
        document.close()
    return pages, unreadable


def _short(text):
    return text if len(text) <= LONGEST else text[: LONGEST - 3] + "..."


def _report(old, new, changes, missing):
    counts = {kind: 0 for kind in ("added", "removed", "changed")}
    for change in changes:
        counts[change.kind] += 1
    lines = [f"From {old} to {new}:"]
    if changes:
        lines.append(", ".join(f"{n} {kind}" for kind, n in counts.items()) + ".")
    else:
        lines.append("No text differences found.")

    for change in changes[:MOST_CHANGES]:
        lines.append("")
        if change.kind == "added":
            lines.append(f"Added on page {change.new_page} of {new}")
            lines.append(f"  {_short(change.new)}")
        elif change.kind == "removed":
            lines.append(f"Removed from page {change.old_page} of {old}")
            lines.append(f"  {_short(change.old)}")
        else:
            lines.append(f"Changed on page {change.old_page} to page {change.new_page}")
            lines.append(f"  before: {_short(change.old)}")
            lines.append(f"  after:  {_short(change.new)}")
    if len(changes) > MOST_CHANGES:
        lines.append(f"\nand {len(changes) - MOST_CHANGES} more differences.")

    for name, pages in missing:
        if pages:
            listed = ", ".join(map(str, pages[:30]))
            lines.append(f"\nNot compared, no usable text: {name}, pages {listed}.")
    lines.append("\nOnly text is compared, not pictures or layout.")
    return "\n".join(lines)


def run(store, data, job):
    from core.compare import compare

    old, old_missing = _pages(store, data.file_id, job)
    new, new_missing = _pages(store, data.other_id, job)
    names = [store.path(i).name for i in (data.file_id, data.other_id)]
    for name, pages in zip(names, (old, new)):
        if not pages:
            raise ToolError(f"{name}: there is no text to compare. It may need OCR.")
    changes = compare(old, new, job.check)
    report = _report(*names, changes, list(zip(names, (old_missing, new_missing))))
    return Results([], report)  # comparing makes no new file


TOOL = Tool(
    name="compare",
    description="Show the text added, removed and changed between two PDFs.",
    group="Read",
    input_model=CompareInput,
    run=run,
    slow=True,
)
