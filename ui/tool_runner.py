"""Runs a tool on a background thread so the window does not freeze."""
from PySide6.QtCore import QThread, Signal

from tools.base import ToolError, run_tool


class ToolRunner(QThread):
    succeeded = Signal(list)  # new file IDs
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
