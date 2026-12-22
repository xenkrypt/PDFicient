"""Runs a tool on a background thread so the window does not freeze."""
from PySide6.QtCore import QThread, Signal

from tools.base import ToolError, run_tool
from tools.remove_blank import find_blank_pages


class ToolRunner(QThread):
    succeeded = Signal(object)  # new file IDs, with a note for some tools
    failed = Signal(str)  # message for the user

    def __init__(self, tool, store, arguments, parent=None):
        super().__init__(parent)
        self.tool = tool
        self.store = store
        self.arguments = arguments

    def run(self):
        try:
            results = run_tool(self.tool, self.store, self.arguments)
        except ToolError as error:
            self.failed.emit(str(error))
        else:
            self.succeeded.emit(results)


class BlankFinder(QThread):
    """Looks for blank pages on a background thread."""

    succeeded = Signal(list)  # page numbers
    failed = Signal(str)

    def __init__(self, store, file_id, parent=None):
        super().__init__(parent)
        self.store = store
        self.file_id = file_id

    def run(self):
        try:
            pages = find_blank_pages(self.store, self.file_id)
        except ToolError as error:
            self.failed.emit(str(error))
        else:
            self.succeeded.emit(pages)
