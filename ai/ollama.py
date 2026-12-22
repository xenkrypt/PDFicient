"""Talks to Ollama on this computer. Only the standard library is used."""
import http.client
import json
import socket
import threading
from urllib.parse import urlsplit

from ai import budget, settings


class OllamaError(Exception):
    """A message that can be shown to the user."""


class Stop:
    """Stops a reply, even while still waiting for the first word."""

    def __init__(self):
        self.event = threading.Event()
        self.socket = None

    def set(self):
        self.event.set()
        if self.socket is not None:
            try:
                self.socket.shutdown(socket.SHUT_RDWR)
                # On Windows only closing the handle itself wakes a waiting
                # read. detach() first, so it is not closed a second time.
                socket.close(self.socket.detach())
            except OSError:
                pass

    def is_set(self):
        return self.event.is_set()


def _request(method, path, body=None, stop=None, timeout=600):
    """Return (connection, response)."""
    address = urlsplit(settings.HOST)
    if address.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise OllamaError("Only Ollama on this computer is allowed.")
    # http.client never goes through a proxy, so nothing can leave the machine
    connection = http.client.HTTPConnection(
        address.hostname, address.port or 11434, timeout=5
    )
    try:
        connection.connect()
        connection.sock.settimeout(timeout)
        if stop is not None:
            stop.socket = connection.sock
        connection.request(
            method, path,
            body=None if body is None else json.dumps(body),
            headers={"Content-Type": "application/json"},
        )
        response = connection.getresponse()
    except (OSError, http.client.HTTPException):
        connection.close()
        raise OllamaError("Ollama is not running. Start the Ollama app.")
    if response.status != 200:
        try:
            detail = json.loads(response.read())["error"]
        except (ValueError, KeyError, OSError):
            detail = f"error {response.status}"
        connection.close()
        raise OllamaError(f"Ollama: {detail}")
    return connection, response


def _ask(method, path, body=None):
    connection, response = _request(method, path, body, timeout=15)
    try:
        return json.loads(response.read())
    except (OSError, ValueError, http.client.HTTPException):
        raise OllamaError("Ollama gave an answer that could not be read.")
    finally:
        connection.close()


def _refuse_cloud(model):
    if model.endswith((":cloud", "-cloud")):
        raise OllamaError(f"{model} is a cloud model. Only local models are allowed.")


def missing_models():
    """Return the models still to be downloaded. Raises if Ollama is off."""
    installed = {item["name"] for item in _ask("GET", "/api/tags").get("models", [])}
    missing = []
    for model in (settings.CHAT_MODEL, settings.EMBED_MODEL):
        _refuse_cloud(model)
        if model not in installed and f"{model}:latest" not in installed:
            missing.append(model)
    return missing


def install_help(missing):
    commands = "\n".join(f"    ollama pull {model}" for model in missing)
    return (
        "Models are missing. Open a terminal and run:\n" + commands + "\n"
        "If the download says Ollama is too old, install the newest one from\n"
        "https://ollama.com/download"
    )


def _check_is_local(model):
    """A cloud model can hide behind an ordinary name."""
    details = _ask("POST", "/api/show", {"model": model})
    if details.get("remote_host") or details.get("remote_model"):
        raise OllamaError(f"{model} runs in the cloud. Only local models are allowed.")


def chat(messages, stop, reply_tokens=None):
    """Yield the reply piece by piece. Ends quietly when stopped."""
    model = settings.CHAT_MODEL
    _refuse_cloud(model)
    _check_is_local(model)
    body = {
        "model": model,
        "messages": messages,
        "stream": True,
        "think": False,
        "options": {
            "num_ctx": settings.CONTEXT_SIZE,
            "num_predict": reply_tokens or settings.REPLY_TOKENS,
        },
    }
    if stop.is_set():
        return
    try:
        connection, response = _request("POST", "/api/chat", body, stop)
    except OllamaError:
        if stop.is_set():
            return
        raise
    try:
        while not stop.is_set():
            line = response.readline()
            if not line:
                raise OllamaError("Ollama stopped before the reply was finished.")
            data = json.loads(line)
            if "error" in data:
                raise OllamaError(f"Ollama: {data['error']}")
            if text := data.get("message", {}).get("content", ""):
                yield text
            if data.get("done"):
                return
    except (OSError, ValueError, http.client.HTTPException):
        if not stop.is_set():
            raise OllamaError("The connection to Ollama was lost.")
    except OllamaError:
        if not stop.is_set():
            raise
    finally:
        connection.close()


def embed(texts, stop=None):
    """Return one vector for each text."""
    model = settings.EMBED_MODEL
    _refuse_cloud(model)
    _check_is_local(model)
    connection, response = _request(
        "POST", "/api/embed", {"model": model, "input": texts}, stop
    )
    try:
        vectors = json.loads(response.read())["embeddings"]
    except (OSError, ValueError, KeyError, http.client.HTTPException):
        raise OllamaError("Ollama could not index the text.")
    finally:
        connection.close()
    if len(vectors) != len(texts):
        raise OllamaError("Ollama could not index the text.")
    return vectors


def choose_tool(messages, tools, stop):
    """Ask which tool comes next.

    Returns (text, [(name, arguments)]), or None if stopped.
    """
    # Ollama silently cuts what does not fit, which would lose instructions
    size = budget.tokens(json.dumps([messages, tools])) + 400  # and the reply
    fits = size <= settings.CONTEXT_SIZE
    context = settings.CONTEXT_SIZE if fits else settings.LARGE_CONTEXT_SIZE
    message = _whole_reply(messages, {"tools": tools}, context, 400, stop)
    if message is None:
        return None
    try:
        calls = [
            (call["function"]["name"], call["function"].get("arguments") or {})
            for call in message.get("tool_calls") or []
        ]
    except (KeyError, TypeError, AttributeError):
        raise OllamaError("Ollama's answer could not be read.")
    return message.get("content", ""), calls


def fill_form(messages, schema, stop):
    """Ask for an answer in the shape of a JSON schema. The model has no tools.

    Returns a dictionary, or None if stopped.
    """
    message = _whole_reply(
        messages, {"format": schema}, settings.CONTEXT_SIZE, 500, stop
    )
    if message is None:
        return None
    try:
        answer = json.loads(message.get("content", ""))
    except ValueError:
        return {}  # nothing is better than something half read
    return answer if isinstance(answer, dict) else {}


def _whole_reply(messages, extra, context, reply_tokens, stop):
    """One answer, not streamed. None if stopped."""
    model = settings.CHAT_MODEL
    _refuse_cloud(model)
    _check_is_local(model)
    body = {
        "model": model,
        "messages": messages,
        **extra,
        "stream": False,
        "think": False,
        "options": {
            "num_ctx": context,
            "num_predict": reply_tokens,
            "temperature": 0,  # the same request should get the same answer
        },
    }
    if stop.is_set():
        return None
    connection = None
    try:
        connection, response = _request("POST", "/api/chat", body, stop)
        message = json.loads(response.read())["message"]
    except OllamaError:
        if stop.is_set():
            return None
        raise
    except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException):
        if stop.is_set():
            return None
        raise OllamaError("Ollama's answer could not be read.")
    finally:
        if connection is not None:
            connection.close()
    return None if stop.is_set() else message
