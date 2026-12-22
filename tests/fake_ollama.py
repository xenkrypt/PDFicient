"""A pretend Ollama on a free local port, so tests need no real model."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeOllama:
    def __init__(self):
        self.models = ["qwen3.5:4b", "nomic-embed-text:latest"]
        self.words = ["Hello", " there"]
        self.details = {}  # the answer to /api/show
        self.stall = threading.Event()  # set it to let a stalled reply go on
        self.stall.set()
        self.requests = []  # bodies sent to /api/chat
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
                fake.requests.append(body)
                fake.stall.wait(20)
                try:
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
