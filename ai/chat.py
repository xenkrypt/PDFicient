"""An ordinary conversation with the local model."""
from ai import budget, ollama

SYSTEM = (
    "You are the assistant inside PDFicient, a PDF program. Answer briefly and "
    "plainly. In this reply you cannot open or read the user's files and you "
    "have not run any tool, so never say you did. The user can ask here to change "
    "pages, watermark, compress, convert, compare, summarize or OCR their PDFs, "
    "or to put invoice details into Excel."
)


def reply(history, stop, model=ollama.chat):
    """Yield the answer to the last message in "history"."""
    messages = [{"role": m["role"], "content": m["content"]} for m in history]
    return model([{"role": "system", "content": SYSTEM}, *budget.recent(messages)], stop)
