"""Keeps what is sent to the model inside its context size.

Ollama silently cuts off text that does not fit, so it is measured first.
"""
from ai import settings

OVERHEAD_TOKENS = 300  # instructions and formatting


def tokens(text):
    """A careful guess. Other scripts use far more tokens than English."""
    plain = sum(1 for character in text if character.isascii())
    return plain // 3 + (len(text) - plain) + 1


def room():
    """Tokens left for text in one request."""
    return settings.CONTEXT_SIZE - settings.REPLY_TOKENS - OVERHEAD_TOKENS


def cut(text, limit):
    """Split text into pieces of at most "limit" tokens, at line or word ends."""
    pieces = []
    while tokens(text) > limit:
        end = len(text) * limit // tokens(text)
        while tokens(text[:end]) > limit:
            end = end * 9 // 10
        at = max(text.rfind("\n", 0, end), text.rfind(" ", 0, end))
        if at < end // 2:
            at = end
        pieces.append(text[:at].strip())
        text = text[at:].strip()
    if text:
        pieces.append(text)
    return pieces


def recent(messages, limit=None):
    """The latest messages that fit. The newest one is always kept."""
    limit = limit or room()
    kept, used = [], 0
    for message in reversed(messages):
        size = tokens(message["content"])
        if kept and used + size > limit:
            break
        if size > limit:
            message = {**message, "content": cut(message["content"], limit)[0]}
        kept.append(message)
        used += size
    return kept[::-1]
