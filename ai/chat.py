"""An ordinary conversation with the local model."""
from ai import budget, ollama

SYSTEM = (
    "You are the assistant inside PDFicient, a PDF program. Answer briefly and "
    "plainly. In this chat you cannot open or read the user's files and you "
    "cannot run tools. To summarize a PDF, the user can use the Summarize button."
)


def reply(history, stop, model=ollama.chat):
    """Yield the answer to the last message in "history"."""
    messages = [{"role": m["role"], "content": m["content"]} for m in history]
    return model([{"role": "system", "content": SYSTEM}, *budget.recent(messages)], stop)
