"""Runs AI work on a background thread so the window stays responsive."""
from PySide6.QtCore import QThread, Signal


class AiWorker(QThread):
    chunk = Signal(str)  # a piece of the reply
    status = Signal(str)
    failed = Signal(str)  # message for the user
    made = Signal(list)  # paths of new files
    confirm = Signal(object)  # something to say yes or no to

    def __init__(self, work, parent=None):
        """work(worker) does the job and reports through the signals."""
        super().__init__(parent)
        self.work = work

    def run(self):
        try:
            self.work(self)
        except Exception as error:  # nothing here may crash the window
            self.failed.emit(str(error))
