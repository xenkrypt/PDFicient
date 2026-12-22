"""The one place for AI settings. Change the model names here."""

HOST = "http://127.0.0.1:11434"  # Ollama on this computer only

CHAT_MODEL = "qwen3.5:4b"  # for a smaller one, try "qwen3.5:2b"
EMBED_MODEL = "nomic-embed-text"

CONTEXT_SIZE = 4096  # tokens the model can see at once; suits 8 GB of RAM
# Used only for a request that needs so many tools that they do not fit above
LARGE_CONTEXT_SIZE = 8192
REPLY_TOKENS = 1024  # room kept for the answer

CHUNK_TOKENS = 300  # size of one searchable piece of a PDF
OVERLAP_TOKENS = 50  # repeated between pieces, so a sentence is not lost
TOP_CHUNKS = 4  # the most pieces given to the model for one question

MAX_TOOL_CALLS = 10  # the most tools one request may run
MAX_RETRIES = 2  # more tries at a step that failed, before giving up
