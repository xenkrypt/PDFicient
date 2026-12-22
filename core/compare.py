"""Finds how the text of two documents differs. No windows or buttons here.

Lines are matched first, and the parts that differ are then compared word by
word. So a paragraph that is only wrapped differently is not a change.
"""
from dataclasses import dataclass
from difflib import SequenceMatcher

AROUND = 6  # unchanged words shown on each side of a change
JOINED = 2  # changes this close together are shown as one
MOST_WORDS = 20_000  # a longer rewritten part is not compared word by word


@dataclass
class Change:
    kind: str  # "added", "removed" or "changed"
    old_page: int
    new_page: int
    old: str  # the words around the change, the changed ones in [brackets]
    new: str


def _split(pages):
    """[(page, text)] as lines, and as words with the page of each."""
    lines, starts, words = [], [], []
    for page, text in pages:
        for line in text.split("\n"):
            found = line.split()
            if found:
                lines.append(" ".join(found))
                starts.append(len(words))
                words += [(page, word) for word in found]
    starts.append(len(words))
    return lines, starts, words


def _opcodes(a, b):
    # autojunk ignores common items, which gives odd results on short texts
    small = len(a) + len(b) <= MOST_WORDS
    return SequenceMatcher(None, a, b, autojunk=not small).get_opcodes()


def _join(ranges):
    """Merge differences that have only a few equal words between them."""
    joined = []
    for a1, a2, b1, b2 in ranges:
        if joined and a1 - joined[-1][1] <= JOINED:
            joined[-1][1], joined[-1][3] = a2, b2
        else:
            joined.append([a1, a2, b1, b2])
    return joined


def _page(words, at):
    if not words:
        return 1
    return words[min(at, len(words) - 1)][0]


def _around(words, first, end):
    before = [w for _, w in words[max(0, first - AROUND) : first]]
    changed = [w for _, w in words[first:end]]
    after = [w for _, w in words[end : end + AROUND]]
    middle = [f"[{' '.join(changed)}]"] if changed else []
    return " ".join(before + middle + after)


def compare(old_pages, new_pages, check=lambda: None):
    """Return the changes from one [(page number, text)] to another."""
    old_lines, old_starts, old_words = _split(old_pages)
    new_lines, new_starts, new_words = _split(new_pages)

    ranges = []
    for tag, i1, i2, j1, j2 in _opcodes(old_lines, new_lines):
        check()
        if tag == "equal":
            continue
        a1, a2 = old_starts[i1], old_starts[i2]
        b1, b2 = new_starts[j1], new_starts[j2]
        if (a2 - a1) + (b2 - b1) > MOST_WORDS:
            ranges.append((a1, a2, b1, b2))
            continue
        inner = _opcodes(
            [w for _, w in old_words[a1:a2]], [w for _, w in new_words[b1:b2]]
        )
        ranges += [
            (a1 + x1, a1 + x2, b1 + y1, b1 + y2)
            for kind, x1, x2, y1, y2 in inner
            if kind != "equal"
        ]

    changes = []
    for a1, a2, b1, b2 in _join(ranges):
        kind = "added" if a1 == a2 else "removed" if b1 == b2 else "changed"
        changes.append(
            Change(
                kind,
                _page(old_words, a1),
                _page(new_words, b1),
                _around(old_words, a1, a2),
                _around(new_words, b1, b2),
            )
        )
    return changes
