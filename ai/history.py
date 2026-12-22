"""Saved chats: one JSON file each, in the app's data folder."""
import json
import os
import re
import time
import uuid
from pathlib import Path


class HistoryError(Exception):
    """A message that can be shown to the user."""


def default_folder():
    return Path(os.environ["LOCALAPPDATA"]) / "PDFicient" / "chats"


def new_chat():
    """A chat that is not saved until save() is called."""
    return {"id": uuid.uuid4().hex, "title": "New chat", "messages": []}


def _message(saved):
    """One message, keeping only what the app wrote. Raises if it is wrong."""
    message = {"role": str(saved["role"]), "content": str(saved["content"])}
    if saved.get("agent"):  # what later requests are told about this reply
        message["agent"] = str(saved["agent"])
    if saved.get("sources"):
        message["sources"] = [
            {"path": str(s["path"]), "name": str(s["name"]), "page": int(s["page"])}
            for s in saved["sources"]
        ]
    return message


class History:
    def __init__(self, folder=None):
        self.folder = Path(folder or default_folder())

    def _path(self, chat_id):
        if not re.fullmatch(r"[0-9a-f]{32}", chat_id):
            raise HistoryError("That is not a chat.")
        return self.folder / f"{chat_id}.json"

    def save(self, chat):
        path = self._path(chat["id"])
        temporary = path.with_suffix(".tmp")
        chat["updated"] = time.time()
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(chat, ensure_ascii=False), "utf-8")
            # Swapped in whole, so a crash cannot leave half a chat
            os.replace(temporary, path)
        except OSError as error:
            raise HistoryError(f"The chat could not be saved: {error.strerror}.")

    def load(self, chat_id):
        try:
            chat = json.loads(self._path(chat_id).read_text("utf-8"))
            messages = [_message(m) for m in chat["messages"]]
            return {
                "id": chat_id,
                "title": str(chat["title"]),
                "messages": messages,
                "updated": float(chat.get("updated", 0)),
            }
        except FileNotFoundError:
            raise HistoryError("This chat's file is gone.")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            raise HistoryError("This chat's file is damaged and cannot be opened.")

    def chats(self):
        """[(ID, title)], newest first. Damaged ones are listed to be deleted."""
        found = []
        for path in self.folder.glob("*.json") if self.folder.is_dir() else []:
            try:
                chat = self.load(path.stem)
                found.append((chat["updated"], path.stem, chat["title"]))
            except HistoryError:
                if re.fullmatch(r"[0-9a-f]{32}", path.stem):
                    found.append((0, path.stem, "(damaged chat)"))
        return [(chat_id, title) for _, chat_id, title in sorted(found, reverse=True)]

    def rename(self, chat_id, title):
        if not title.strip():
            raise HistoryError("Type a name for the chat.")
        chat = self.load(chat_id)
        chat["title"] = title.strip()
        self.save(chat)

    def delete(self, chat_id):
        try:
            self._path(chat_id).unlink(missing_ok=True)
        except OSError as error:
            raise HistoryError(f"The chat could not be deleted: {error.strerror}.")
