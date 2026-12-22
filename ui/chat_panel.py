"""The panel for chatting with the local model and summarizing PDFs."""
from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ai import chat, ollama, summarize
from ai.history import History, HistoryError, new_chat
from ui.ai_worker import AiWorker

NAMES = {"user": "You", "assistant": "Assistant"}


class ChatPanel(QWidget):
    finished = Signal()  # a reply has ended, however it ended

    def __init__(self, current_file, history=None):
        """current_file() gives (path, name) of the selected PDF, or None."""
        super().__init__()
        self.setObjectName("chatPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.current_file = current_file
        self.history = history or History()
        self.chat = new_chat()
        self.worker = None
        self.stopper = None
        self.checker = None
        self.answer = ""
        self.ready = False  # Ollama is running and the chat model is there
        self._build()
        self._fill_chats()
        self._show_chat()

    def _build(self):
        layout = QVBoxLayout(self)

        row = QHBoxLayout()
        self.chats = QComboBox()
        self.chats.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.chats.activated.connect(self._open_chosen)
        layout.addWidget(self.chats)
        self.new_button = self._button("New", self._new_chat)
        self.rename_button = self._button("Rename", self._rename_chat)
        self.delete_button = self._button("Delete", self._delete_chat)
        for button in (self.new_button, self.rename_button, self.delete_button):
            row.addWidget(button)
        layout.addLayout(row)

        self.setup = QLabel()
        self.setup.setWordWrap(True)
        self.setup.setTextFormat(Qt.TextFormat.PlainText)
        self.setup.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.setup)
        self.check_button = self._button("Check again", self.check_setup)
        layout.addWidget(self.check_button)

        # Plain text: nothing a model writes can load pictures or run links
        self.transcript = QPlainTextEdit()
        self.transcript.setReadOnly(True)
        layout.addWidget(self.transcript, 1)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)

        row = QHBoxLayout()
        row.addWidget(QLabel("Pages"))
        self.pages = QLineEdit("all")
        row.addWidget(self.pages, 1)
        self.summarize_button = self._button("Summarize PDF", self._summarize)
        row.addWidget(self.summarize_button)
        layout.addLayout(row)

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("Ask something. Shift+Enter for a new line.")
        self.input.setFixedHeight(70)
        self.input.setTabChangesFocus(True)
        self.input.installEventFilter(self)
        layout.addWidget(self.input)

        row = QHBoxLayout()
        row.addStretch()
        self.stop_button = self._button("Stop", self.stop)
        self.send_button = self._button("Send", self._send)
        row.addWidget(self.stop_button)
        row.addWidget(self.send_button)
        layout.addLayout(row)
        self._update_buttons()

    def _button(self, text, action):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.clicked.connect(action)
        return button

    def eventFilter(self, source, event):
        if event.type() == QEvent.Type.KeyPress and event.key() in (
            Qt.Key.Key_Return, Qt.Key.Key_Enter,
        ):
            if not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self._send()
                return True
        return super().eventFilter(source, event)

    # Setup

    def check_setup(self):
        if self.checker is not None and self.checker.isRunning():
            return
        self.setup.setText("Checking Ollama...")
        self.setup.show()

        def work(worker):
            missing = ollama.missing_models()
            worker.chunk.emit("\n".join(missing))

        self.checker = AiWorker(work, self)
        self.checker.chunk.connect(self._checked)
        self.checker.failed.connect(self._check_failed)
        self.checker.start()

    def _checked(self, missing):
        missing = missing.split("\n") if missing else []
        self.ready = ollama.settings.CHAT_MODEL not in missing
        self.setup.setText(ollama.install_help(missing) if missing else "")
        self.setup.setVisible(bool(missing))
        self.check_button.setVisible(bool(missing))
        self._update_buttons()

    def _check_failed(self, message):
        self.ready = False
        self.setup.setText(
            f"{message}\n\nIf Ollama is not installed, get it from "
            "https://ollama.com/download\nAll other tools work without it."
        )
        self.setup.show()
        self.check_button.show()
        self._update_buttons()

    # Saved chats

    def _fill_chats(self):
        self.chats.clear()
        saved = self.history.chats()
        if self.chat["id"] not in [chat_id for chat_id, _ in saved]:
            self.chats.addItem(self.chat["title"], self.chat["id"])
        for chat_id, title in saved:
            self.chats.addItem(title, chat_id)
        self.chats.setCurrentIndex(self.chats.findData(self.chat["id"]))
        self._update_buttons()

    def _open_chosen(self):
        chat_id = self.chats.currentData()
        if chat_id == self.chat["id"]:
            return
        try:
            self.chat = self.history.load(chat_id)
        except HistoryError as error:
            # Keep it selected, so Delete can remove the damaged file
            self.chat = {"id": chat_id, "title": "(damaged chat)", "messages": []}
            self.status.setText(str(error))
            self.transcript.clear()
            self._update_buttons()
            return
        self.status.clear()
        self._show_chat()
        self._fill_chats()

    def _new_chat(self):
        self.chat = new_chat()
        self.status.clear()
        self._show_chat()
        self._fill_chats()
        self.input.setFocus()

    def _rename_chat(self):
        title, ok = QInputDialog.getText(
            self, "Rename chat", "Name", text=self.chat["title"]
        )
        if not ok:
            return
        try:
            self.history.rename(self.chat["id"], title)
            self.chat["title"] = title.strip()
        except HistoryError as error:
            QMessageBox.warning(self, "Rename chat", str(error))
        self._fill_chats()

    def _delete_chat(self):
        answer = QMessageBox.question(
            self, "Delete chat", f'Delete "{self.chats.currentText()}" for good?'
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.history.delete(self.chat["id"])
        except HistoryError as error:
            QMessageBox.warning(self, "Delete chat", str(error))
            return
        self._new_chat()

    def _save(self):
        try:
            self.history.save(self.chat)
        except HistoryError as error:
            self.status.setText(str(error))

    # Talking

    def _show_chat(self):
        self.transcript.setPlainText(
            "".join(
                f"{NAMES.get(m['role'], m['role'])}\n{m['content']}\n\n"
                for m in self.chat["messages"]
            )
        )
        self.transcript.moveCursor(QTextCursor.MoveOperation.End)
        self._update_buttons()

    def _add(self, text):
        # Only follow new text if the user has not scrolled up to read
        bar = self.transcript.verticalScrollBar()
        at_end = bar.value() >= bar.maximum() - 4
        cursor = QTextCursor(self.transcript.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(text)
        if at_end:
            bar.setValue(bar.maximum())

    def _send(self):
        text = self.input.toPlainText().strip()
        if not text or not self.ready or self.worker is not None:
            return
        self.input.clear()
        history = [*self.chat["messages"], {"role": "user", "content": text}]

        def work(worker, stop):
            for piece in chat.reply(history, stop):
                worker.chunk.emit(piece)

        self._start(text, work)

    def _summarize(self):
        file = self.current_file()
        if file is None:
            self.status.setText("Select one PDF in the file list first.")
            return
        path, name = file
        choice = self.pages.text()
        which = "" if choice.strip().lower() == "all" else f", pages {choice}"

        def work(worker, stop):
            worker.status.emit("Reading the PDF...")
            pages, unreadable = summarize.read_pdf_pages(path, choice)
            if unreadable:
                worker.chunk.emit(summarize.ocr_advice(unreadable) + "\n\n")
            if not pages:
                return
            for piece in summarize.summarize(pages, stop, progress=worker.status.emit):
                worker.chunk.emit(piece)

        self._start(f"Summarize {name}{which}", work)

    def _start(self, request, work):
        if not self.chat["messages"]:
            self.chat["title"] = request[:40]
        self.chat["messages"].append({"role": "user", "content": request})
        self._save()
        self._fill_chats()
        self._show_chat()
        self._add("Assistant\n")
        self.answer = ""
        self.stopper = ollama.Stop()
        stop = self.stopper
        self.worker = AiWorker(lambda worker: work(worker, stop), self)
        self.worker.chunk.connect(self._got_chunk)
        self.worker.status.connect(self.status.setText)
        self.worker.failed.connect(self._failed)
        self.worker.finished.connect(self._done)
        self.status.setText("Thinking...")
        self._update_buttons()
        self.worker.start()

    def _got_chunk(self, text):
        self.answer += text
        self._add(text)

    def _failed(self, message):
        self.answer += f"\n[{message}]"
        if "Ollama is not running" in message:
            self._check_failed(message)

    def stop(self):
        if self.stopper is not None:
            self.stopper.set()
            self.status.setText("Stopping...")

    def _done(self):
        stopped = self.stopper.is_set()
        answer = self.answer.strip()
        if stopped:
            answer = f"{answer}\n[stopped]".strip()
        self.chat["messages"].append({"role": "assistant", "content": answer})
        self.worker.deleteLater()
        self.worker = None
        self.status.clear()
        self._save()
        self._show_chat()
        self.finished.emit()

    def shut_down(self):
        """Stop the reply and save it before the window closes."""
        if self.worker is not None:
            self.stopper.set()
            self.worker.wait()
            self.worker.finished.disconnect(self._done)
            self._done()
        if self.checker is not None:
            self.checker.wait()

    def _update_buttons(self):
        idle = self.worker is None
        damaged = self.chat["title"] == "(damaged chat)"
        saved = bool(self.chat["messages"])
        self.chats.setEnabled(idle)
        self.new_button.setEnabled(idle)
        self.rename_button.setEnabled(idle and saved)
        self.delete_button.setEnabled(idle and (saved or damaged))
        self.send_button.setEnabled(idle and self.ready and not damaged)
        self.summarize_button.setEnabled(idle and self.ready and not damaged)
        self.stop_button.setEnabled(not idle)
