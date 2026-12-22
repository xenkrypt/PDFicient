"""A pretend Ollama on a free local port, so tests need no real model."""
import json
import re
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def fake_vector(text):
    """Texts that share words get vectors that point the same way."""
    vector = [0.0] * 128
    for word in re.findall(r"[a-z]{3,}", text.lower()):
        vector[zlib.crc32(word.encode()) % 127] += 1
    vector[127] = 0.01  # never all zeros
    return vector


class FakeOllama:
    def __init__(self):
        self.models = ["qwen3.5:4b", "nomic-embed-text:latest"]
        self.words = ["Hello", " there"]
        self.details = {}  # the answer to /api/show
        self.stall = threading.Event()  # set it to let a stalled reply go on
        self.stall.set()
        self.requests = []  # bodies sent to /api/chat
        self.tool_calls = []  # (name, arguments) for the next requests with tools
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *arguments):
                pass

            def send(self, *lines):
                self.send_response(200)
                self.end_headers()
                for line in lines:
                    self.wfile.write(json.dumps(line).encode() + b"\n")

            def do_GET(self):
                self.send({"models": [{"name": name} for name in fake.models]})

            def do_POST(self):
                length = int(self.headers["Content-Length"])
                body = json.loads(self.rfile.read(length))
                if self.path == "/api/show":
                    return self.send(fake.details)
                if self.path == "/api/embed":
                    vectors = [fake_vector(text) for text in body["input"]]
                    return self.send({"embeddings": vectors})
                fake.requests.append(body)
                fake.stall.wait(20)
                try:
                    if "tools" in body:  # one whole answer, not streamed
                        calls = [fake.tool_calls.pop(0)] if fake.tool_calls else []
                        calls = [
                            {"function": {"name": name, "arguments": arguments}}
                            for name, arguments in calls
                        ]
                        return self.send({"message": {"tool_calls": calls}})
                    self.send(
                        *[{"message": {"content": word}} for word in fake.words],
                        {"done": True},
                    )
                except OSError:
                    pass  # the reader stopped

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.address = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.stall.set()
        self.server.shutdown()
        self.server.server_close()
