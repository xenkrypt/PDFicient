"""Gives every file an ID, so tools never pass file paths around."""
import io
import os
import threading
from pathlib import Path


def default_output_folder():
    """Where new files are made. Not in Documents, which OneDrive may upload."""
    return Path(os.environ["LOCALAPPDATA"]) / "PDFicient" / "output"


class FileStore:
    def __init__(self, output_folder):
        self.output_folder = Path(output_folder)
        self._paths = {}  # file ID -> path
        self._lock = threading.Lock()  # the agent adds files from its own thread

    def add(self, path):
        """Return the ID for a file. The same file always gets the same ID."""
        path = Path(path).resolve()
        with self._lock:
            for file_id, known in self._paths.items():
                if os.path.normcase(known) == os.path.normcase(path):
                    return file_id
            file_id = f"file{len(self._paths) + 1}"
            self._paths[file_id] = path
            return file_id

    def knows(self, path):
        """True if this file already has an ID."""
        path = os.path.normcase(Path(path).resolve())
        return any(os.path.normcase(known) == path for known in self._paths.values())

    def path(self, file_id):
        """Return the path for an ID. Raises KeyError for an unknown ID."""
        return self._paths[file_id]

    def save(self, writer, name):
        """Write a new PDF to the output folder and return its ID."""
        buffer = io.BytesIO()
        writer.write(buffer)
        return self.save_bytes(buffer.getvalue(), name)

    def save_bytes(self, data, name, folder=None):
        """Write data to a new file and return its ID.

        The file goes in the output folder unless another folder is given.

        An existing file is never replaced: "merged.pdf" is followed by
        "merged (2).pdf".
        """
        folder = Path(folder or self.output_folder)
        folder.mkdir(parents=True, exist_ok=True)
        stem, suffix = Path(name).stem, Path(name).suffix
        path = folder / name
        number = 1
        while path.exists():
            number += 1
            path = folder / f"{stem} ({number}){suffix}"

        with path.open("xb") as stream:  # "x" refuses to overwrite
            try:
                stream.write(data)
            except BaseException:
                stream.close()
                path.unlink()  # do not leave a half-written file
                raise
        return self.add(path)
