"""Cuts page text into small pieces that remember their page."""
from dataclasses import dataclass

from ai import budget, settings


@dataclass(frozen=True)
class Chunk:
    page: int  # starting at 1
    text: str


def chunk_pages(pages):
    """Turn [(page number, text)] into Chunks. A chunk never spans two pages."""
    step = settings.CHUNK_TOKENS - settings.OVERLAP_TOKENS
    chunks = []
    for number, text in pages:
        previous = ""
        for piece in budget.cut(text, step):
            # Start with the end of the piece before
            tail = previous[-settings.OVERLAP_TOKENS * 3 :]
            while budget.tokens(tail) > settings.OVERLAP_TOKENS:
                tail = tail[len(tail) // 4 + 1 :]
            tail = tail.partition(" ")[2]  # do not begin mid-word
            chunks.append(Chunk(number, f"{tail} {piece}".strip()))
            previous = piece
    return chunks
