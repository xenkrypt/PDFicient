"""The panel for chatting, running tools and asking about PDFs."""
import threading

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from ai import agent, ask, chat, extract, ollama, summarize
from ai.history import History, HistoryError, new_chat
from ai.index import Index
from ai.ocr_offer import OcrOffer
from core.fields import DEFAULT_FIELDS
from tools.base import ToolError
from ui.ai_worker import AiWorker

NAMES = {"user": "You", "assistant": "Assistant"}


class Confirmation:
    """Something to ask the user that a worker thread waits for."""

    def __init__(self, kind, file_id, pages):
        self.kind, self.file_id, self.pages = kind, file_id, pages
        self.answer = None  # the pages or files to go ahead with
        self.done = threading.Event()


class ChatPanel(QWidget):
    busy_changed = Signal()  # a reply has started or ended
    source_clicked = Signal(str, int)  # path and page number
    files_made = Signal(list)  # paths of files a tool made

    def __init__(
        self, selected_files, store, all_files, confirm, history=None, index=None
    ):
        """selected_files() and all_files() give [(path, name)] of PDFs.

        confirm(kind, file ID, pages) asks the user for a yes or for files,
        as ai.agent.run describes.
        """
        super().__init__()
        self.setObjectName("chatPanel")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.selected_files = selected_files
        self.store = store
        self.all_files = all_files
        self.confirm = confirm
        self.outcome = None  # how the agent's last request ended
        self.ocr = OcrOffer()  # remembers what was answered for each scan
        self.history = history or History()
        self.index = index or Index()
        self.chat = new_chat()
        self.worker = None
        self.stopper = None
        self.checker = None
        self.answer = ""
        self.ready = False  # Ollama is running and the chat model is there
        self.can_ask = False  # the embedding model is there too
        self.links = []  # the sources behind each link in the transcript
        self.result = None  # what the running question found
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
        # Model text is only ever inserted as plain text, so the only links
        # are the sources the app adds itself
        self.transcript = QTextBrowser()
        self.transcript.setOpenLinks(False)
        self.transcript.anchorClicked.connect(self._open_link)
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

        self.ask_box = QCheckBox("Answer from the selected PDFs")
        self.ask_box.setToolTip("Ctrl+click in the file list to choose several.")
        layout.addWidget(self.ask_box)

        self.input = QPlainTextEdit()
        self.input.setPlaceholderText(
            "Ask something, or say what to do. Shift+Enter for a new line."
        )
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
        self.can_ask = self.ready and ollama.settings.EMBED_MODEL not in missing
        self.setup.setText(ollama.install_help(missing) if missing else "")
        self.setup.setVisible(bool(missing))
        self.check_button.setVisible(bool(missing))
        self._update_buttons()

    def _check_failed(self, message):
        self.ready = self.can_ask = False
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
        self.transcript.clear()
        self.links = []
        for message in self.chat["messages"]:
            name = NAMES.get(message["role"], message["role"])
            self._add(f"{name}\n{message['content']}\n")
            if message.get("sources"):
                self._add_sources(message["sources"])
            self._add("\n")
        self.transcript.moveCursor(QTextCursor.MoveOperation.End)
        self._update_buttons()

    def _add_sources(self, sources):
        self._add("Sources:\n")
        for source in sources:
            link = QTextCharFormat()
            link.setAnchor(True)
            link.setAnchorHref(str(len(self.links)))
            link.setFontUnderline(True)
            link.setForeground(self.palette().highlight())
            self.links.append(source)
            self._add(f"{source['name']}, page {source['page']}", link)
            self._add("\n")

    def _open_link(self, url):
        source = self.links[int(url.toString())]
        self.source_clicked.emit(source["path"], source["page"])

    def _add(self, text, style=None):
        # Only follow new text if the user has not scrolled up to read
        bar = self.transcript.verticalScrollBar()
        at_end = bar.value() >= bar.maximum() - 4
        cursor = QTextCursor(self.transcript.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        # Without a style of its own, text must not continue a link
        cursor.insertText(text, style or QTextCharFormat())
        if at_end:
            bar.setValue(bar.maximum())

    def _send(self):
        """Every message goes to the agent first. Questions come back from it."""
        text = self.input.toPlainText().strip()
        if not text or not self.ready or self.worker is not None:
            return
        self.input.clear()
        earlier = list(self.chat["messages"])
        chosen = self.selected_files()
        from_documents = self.ask_box.isChecked()
        selected = {path for path, _ in chosen}
        files = [
            (self.store.add(path), name, path in selected)
            for path, name in self.all_files()
        ]
        outcome, result = agent.Outcome(), ask.Answer()

        def work(worker, stop):
            agent.run(
                text, files, earlier, self.store, stop, outcome,
                show=worker.chunk.emit, made=worker.made.emit,
                confirm=self._asker(worker, stop), progress=worker.status.emit,
                index=self.index if self.can_ask else None, ocr=self.ocr,
            )
            if outcome.kind != "question" or stop.is_set():
                return
            if not from_documents:
                history = [*earlier, {"role": "user", "content": text}]
                pieces = chat.reply(history, stop)
            elif not chosen:
                pieces = ["Select one or more PDFs in the file list first."]
            elif not self.can_ask:
                model = ollama.settings.EMBED_MODEL
                pieces = [f"Asking needs {model}. See the note above."]
            else:
                readable = [
                    self._readable(worker, stop, file_id)
                    for file_id, _, selected in files
                    if selected
                ]
                if stop.is_set():
                    return
                documents = [
                    (str(self.store.path(i)), self.store.path(i).name)
                    for i in readable
                ]
                pieces = ask.ask(
                    text, documents, self.index, stop, result,
                    progress=worker.status.emit,
                )
            for piece in pieces:
                worker.chunk.emit(piece)

        self.outcome, self.result = outcome, result
        self._start(text, work)

    def _asker(self, worker, stop):
        """A confirm() that a worker thread can call and wait on."""
        def confirm(kind, file_id, pages):
            request = Confirmation(kind, file_id, pages)
            worker.confirm.emit(request)
            while not request.done.wait(0.1):
                if stop.is_set():
                    return None
            return request.answer

        return confirm

    def _readable(self, worker, stop, file_id, choice="all"):
        """Offer OCR for a scan. Return the file ID to read."""
        try:
            new_id, path = self.ocr.offer(
                self.store, file_id, stop, self._asker(worker, stop),
                worker.chunk.emit, worker.status.emit, choice,
            )
        except ToolError:
            return file_id  # reading it will say what is wrong
        if path is not None:
            worker.made.emit([path])
        return new_id

    def _confirm(self, request):
        try:
            if not self.stopper.is_set():
                request.answer = self.confirm(
                    request.kind, request.file_id, request.pages
                )
        finally:
            request.done.set()  # or the agent would wait for ever

    def _summarize(self):
        files = self.selected_files()
        if len(files) != 1:
            self.status.setText("Select one PDF in the file list first.")
            return
        [(path, name)] = files
        choice = self.pages.text()
        which = "" if choice.strip().lower() == "all" else f", pages {choice}"

        file_id = self.store.add(path)

        def work(worker, stop):
            readable = self._readable(worker, stop, file_id, choice)
            if stop.is_set():
                return
            worker.status.emit("Reading the PDF...")
            pages, unreadable = summarize.read_pdf_pages(
                self.store.path(readable), choice
            )
            if unreadable:
                worker.chunk.emit(summarize.ocr_advice(unreadable) + "\n\n")
            if not pages:
                return
            for piece in summarize.summarize(pages, stop, progress=worker.status.emit):
                worker.chunk.emit(piece)

        self._start(f"Summarize {name}{which}", work)

    def to_excel(self, files):
        """Read invoices [(path, name)], then let the user check and save them."""
        if self.worker is not None:
            self.status.setText("Wait for the current reply to finish.")
            return
        names = self.confirm("excel_fields", None, DEFAULT_FIELDS)
        if not names:
            return
        ids = [self.store.add(path) for path, _ in files]

        def work(worker, stop):
            asker = self._asker(worker, stop)
            invoices = extract.read_invoices(
                self.store, ids, names, stop, self.ocr, asker,
                worker.chunk.emit, worker.status.emit,
            )
            if not invoices:
                return
            done = asker("excel_review", None, (names, invoices))
            if not stop.is_set():
                worker.chunk.emit("\n" + (done or "Nothing was written to Excel."))

        count = len(files)
        which = files[0][1] if count == 1 else f"{count} files"
        self._start(f"Put {', '.join(names)} from {which} into Excel", work)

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
        self.worker.made.connect(self.files_made)
        self.worker.confirm.connect(self._confirm)
        self.worker.failed.connect(self._failed)
        self.worker.finished.connect(self._done)
        self.status.setText("Thinking...")
        self._update_buttons()
        self.busy_changed.emit()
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
        message = {"role": "assistant", "content": answer}
        sources = self.result.sources if self.result is not None else []
        if self.outcome is not None:
            sources = self.outcome.sources + sources
        if sources:
            message["sources"] = sources
        if self.outcome is not None and self.outcome.memo:
            message["agent"] = self.outcome.memo
        self.outcome = self.result = None
        self.chat["messages"].append(message)
        self.worker.deleteLater()
        self.worker = None
        self.status.clear()
        self._save()
        self._show_chat()
        self.busy_changed.emit()

    def shut_down(self):
        """Stop the reply and save it before the window closes."""
        if self.worker is not None:
            self.stopper.set()
            self.worker.wait()
            self.worker.finished.disconnect(self._done)
            self._done()
        if self.checker is not None:
            self.checker.wait()
        self.index.close()

    def forget(self, path):
        """Delete the index of a file that was removed from the app."""
        try:
            self.index.remove(path)
        except Exception as error:  # the file list must still work
            self.status.setText(f"The index could not be deleted: {error}")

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
