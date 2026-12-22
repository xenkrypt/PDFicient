"""The one place for AI settings. Change the model names here."""

HOST = "http://127.0.0.1:11434"  # Ollama on this computer only

CHAT_MODEL = "qwen3.5:4b"  # for a smaller one, try "qwen3.5:2b"
EMBED_MODEL = "nomic-embed-text"

CONTEXT_SIZE = 4096  # tokens the model can see at once; suits 8 GB of RAM
REPLY_TOKENS = 1024  # room kept for the answer
