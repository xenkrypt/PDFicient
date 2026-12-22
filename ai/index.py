"""The searchable index of PDFs, kept on this computer with Qdrant local mode.

A file is known by a fingerprint of its contents, so it is indexed only once,
and again only if it changes. A small list beside the database records which
fingerprint each path had, so removing a file finds its index.
"""
import hashlib
import json
import os
import re
import threading
import uuid
from pathlib import Path

from ai import ollama, settings
from ai.chunks import chunk_pages
from ai.summarize import read_pdf_pages

BATCH = 16


class LibraryError(Exception):
    """A message that can be shown to the user."""


def default_folder():
    return Path(os.environ["LOCALAPPDATA"]) / "PDFicient" / "index"


def fingerprint(path):
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as file:
            while block := file.read(1 << 20):
                digest.update(block)
    except OSError:
        raise LibraryError(f"{Path(path).name}: the file could not be read.")
    return digest.hexdigest()


def _collection():
    # Vectors from different models cannot be mixed
    return "chunks_" + re.sub(r"\W", "_", settings.EMBED_MODEL)


def _key(path):
    return os.path.normcase(Path(path).resolve())


class Index:
    def __init__(self, folder=None):
        self.folder = Path(folder or default_folder())
        self._client = None  # opened on first use: Qdrant is slow to load
        self._lock = threading.RLock()

    # The list of indexed files

    def _files(self):
        try:
            files = json.loads((self.folder / "files.json").read_text("utf-8"))
            return files if isinstance(files, dict) else {}
        except (OSError, ValueError):
            return {}  # lost or damaged: files are simply indexed again

    def _write_files(self, files):
        self.folder.mkdir(parents=True, exist_ok=True)
        temporary = self.folder / "files.tmp"
        temporary.write_text(json.dumps(files), "utf-8")
        os.replace(temporary, self.folder / "files.json")

    def entry(self, path):
        return self._files().get(_key(path))

    # The database

    def _database(self):
        if self._client is None:
            from qdrant_client import QdrantClient

            try:
                self._client = QdrantClient(
                    path=str(self.folder / "qdrant"),
                    force_disable_check_same_thread=True,
                )
            except RuntimeError:
                raise LibraryError(
                    "The index is in use. Close the other PDFicient window."
                )
        return self._client

    def close(self):
        with self._lock:
            if self._client is not None:
                self._client.close()
                self._client = None

    def _only(self, keys):
        from qdrant_client import models

        match = models.MatchAny(any=list(keys))
        return models.Filter(must=[models.FieldCondition(key="file", match=match)])

    def _delete(self, key):
        database = self._database()
        for collection in database.get_collections().collections:
            database.delete(collection.name, points_selector=self._only([key]))

    def add(self, path, stop, embed=ollama.embed, progress=lambda text: None):
        """Index a file unless it already is. Returns its entry, or None if stopped.

        The entry holds "key" and "unreadable", the pages without usable text.
        """
        from qdrant_client import models

        name = Path(path).name
        key = fingerprint(path)
        with self._lock:
            files = self._files()
            for entry in files.values():
                if entry.get("key") == key and entry.get("model") == _collection():
                    if files.get(_key(path)) != entry:
                        self._forget(path, files)
                        files[_key(path)] = entry
                        self._write_files(files)
                    return entry

        progress(f"Reading {name}...")
        pages, unreadable = read_pdf_pages(path, "all")
        chunks = chunk_pages(pages)
        points = []
        for start in range(0, len(chunks), BATCH):
            if stop.is_set():
                return None
            batch = chunks[start : start + BATCH]
            progress(f"Indexing {name}: {start} of {len(chunks)} pieces...")
            vectors = embed([f"search_document: {c.text}" for c in batch], stop)
            points.extend(
                models.PointStruct(
                    id=uuid.uuid4().hex,
                    vector=vector,
                    payload={"file": key, "page": chunk.page, "text": chunk.text},
                )
                for chunk, vector in zip(batch, vectors)
            )
        if stop.is_set():
            return None

        entry = {"key": key, "model": _collection(), "unreadable": unreadable}
        with self._lock:
            database = self._database()
            if points:
                if not database.collection_exists(_collection()):
                    size = len(points[0].vector)
                    database.create_collection(
                        _collection(),
                        vectors_config=models.VectorParams(
                            size=size, distance=models.Distance.COSINE
                        ),
                    )
                self._delete(key)  # whatever an interrupted run left behind
                database.upsert(_collection(), points)
            files = self._files()
            self._forget(path, files)  # an older version of this file
            files[_key(path)] = entry
            self._write_files(files)  # last, so half an index never counts
        return entry

    def _forget(self, path, files):
        old = files.pop(_key(path), None)
        # Another file with the same contents may still be using the pieces
        if old and all(e.get("key") != old["key"] for e in files.values()):
            self._delete(old["key"])

    def remove(self, path):
        """Delete a file's index. Does nothing if it was never indexed."""
        with self._lock:
            files = self._files()
            if _key(path) in files:
                self._forget(path, files)
                self._write_files(files)

    def search(self, vector, keys, limit):
        """[(file key, page, text)] for the closest pieces, best first."""
        with self._lock:
            database = self._database()
            if not database.collection_exists(_collection()):
                return []
            found = database.query_points(
                _collection(),
                query=vector,
                query_filter=self._only(keys),
                limit=limit,
            ).points
        return [
            (p.payload["file"], p.payload["page"], p.payload["text"]) for p in found
        ]
