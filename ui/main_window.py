import os
import shutil
from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QKeySequence, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QToolBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core import tesseract
from core.file_store import FileStore, default_output_folder
from core.pdf_file import PdfError, open_pdf
from tools.base import ToolError
from tools.metadata import read_metadata
from tools.registry import TOOLS
from ui.chat_panel import ChatPanel
from ui.excel_dialogs import FieldsDialog, read_for_user, review_and_save
from ui.preview import Preview
from ui.tool_dialogs import (
    AddImageDialog,
    AddTextDialog,
    BlankPagesDialog,
    CompressDialog,
    ExtractDialog,
    ExtractTextDialog,
    IMAGE_FILTER,
    ImagesToPdfDialog,
    MergeDialog,
    MetadataDialog,
    PageNumbersDialog,
    PdfToImagesDialog,
    ReportDialog,
    RotateDialog,
    RunOcrDialog,
    SearchableDialog,
    SplitDialog,
    TesseractDialog,
    TextToPdfDialog,
    WatermarkDialog,
)
from ui.tool_runner import BlankFinder, ToolRunner

# The Edit menu, in order
EDIT_TOOLS = {
    "watermark": WatermarkDialog,
    "page_numbers": PageNumbersDialog,
    "add_text": AddTextDialog,
    "add_image": AddImageDialog,
    "metadata": MetadataDialog,
    "compress": CompressDialog,
}

# The Convert menu. These work on the selected PDF:
FROM_PDF = {"pdf_to_images": PdfToImagesDialog, "extract_text": ExtractTextDialog}
# and these make a new PDF from other files
TO_PDF = {"images_to_pdf": ImagesToPdfDialog, "text_to_pdf": TextToPdfDialog}

# The Scans menu. None means the tool has nothing to ask.
SCAN_TOOLS = {
    "detect_scans": None,
    "run_ocr": RunOcrDialog,
    "searchable_pdf": SearchableDialog,
}

# How each tool is named on screen, when its own name would read badly
LABELS = {
    "compare": "Compare",
    "delete": "Delete pages",
    "reorder": "Reorder",
    "remove_blank": "Remove blank pages",
    "page_numbers": "Page numbers",
    "add_text": "Add text",
    "add_image": "Add image",
    "pdf_to_images": "PDF to images",
    "images_to_pdf": "Images to PDF",
    "text_to_pdf": "Text to PDF",
    "extract_text": "Extract text",
    "detect_scans": "Find scanned pages",
    "run_ocr": "Run OCR",
    "searchable_pdf": "Make searchable PDF",
}

# Colours for each theme: window, panel, text, muted text, border, highlight, behind pages
THEMES = {
    "dark": ("#1e1f22", "#26282c", "#e3e4e6", "#8b8e94", "#35373c", "#3d6fb4", "#141517"),
    "light": ("#f5f5f6", "#ffffff", "#1f2023", "#6b6e74", "#dcdde0", "#2f6fc4", "#e4e5e8"),
}


def apply_theme(name):
    window, panel, text, muted, border, highlight, behind_page = THEMES[name]
    palette = QPalette()
    roles = {
        QPalette.ColorRole.Window: window,
        QPalette.ColorRole.Dark: behind_page,
        QPalette.ColorRole.Base: panel,
        QPalette.ColorRole.AlternateBase: window,
        QPalette.ColorRole.Button: panel,
        QPalette.ColorRole.ToolTipBase: panel,
        QPalette.ColorRole.WindowText: text,
        QPalette.ColorRole.Text: text,
        QPalette.ColorRole.ButtonText: text,
        QPalette.ColorRole.ToolTipText: text,
        QPalette.ColorRole.PlaceholderText: muted,
        QPalette.ColorRole.Highlight: highlight,
        QPalette.ColorRole.HighlightedText: "#ffffff",
    }
    for role, colour in roles.items():
        palette.setColor(role, QColor(colour))
    for role in (QPalette.ColorRole.Text, QPalette.ColorRole.ButtonText):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(muted))

    app = QApplication.instance()
    app.setPalette(palette)
    app.setStyleSheet(f"""
        QToolBar {{ border: none; border-bottom: 1px solid {border};
                    padding: 6px; spacing: 4px; }}
        QToolButton {{ padding: 6px 8px; border: none; border-radius: 4px; }}
        QToolButton:hover {{ background: {border}; }}
        QToolButton:disabled {{ color: {muted}; }}
        QToolButton:checked {{ background: {border}; }}
        QWidget#chatPanel {{ background: {panel}; }}
        QToolButton::menu-indicator {{ image: none; }}
        QListWidget#thumbnails::item {{ padding: 4px; }}
        QListWidget {{ background: {panel}; border: none;
                       border-right: 1px solid {border}; padding: 6px; outline: 0; }}
        QListWidget::item {{ padding: 8px; border-radius: 4px; }}
        QListWidget::item:selected {{ background: {highlight}; color: #ffffff; }}
        QSplitter::handle {{ background: {border}; width: 1px; }}
        QLabel#heading {{ color: {muted}; padding: 10px 14px 4px 14px; }}
        QWidget#sidebar {{ background: {panel}; }}
        QWidget#previewBar {{ border-bottom: 1px solid {border}; }}
        QPdfView {{ border: none; }}
        QStatusBar {{ border-top: 1px solid {border}; color: {muted}; }}
    """)


class MainWindow(QMainWindow):
    def __init__(self, output_folder=None, chat_history=None, index=None):
        super().__init__()
        self.files = FileStore(output_folder or default_output_folder())
        self.runner = None  # the tool that is running, if any
        self.chat_history = chat_history
        self.index = index
        self.setWindowTitle("PDFicient")
        self.resize(1100, 680)

        self.settings = QSettings()
        self.theme = self.settings.value("theme", "dark")
        if self.theme not in THEMES:
            self.theme = "dark"

        self._build_toolbar()
        self._build_body()
        thumbnails = self.preview.thumbnails
        thumbnails.itemSelectionChanged.connect(self._update_actions)
        thumbnails.order_changed.connect(self._update_actions)
        self.preview.save_order_button.clicked.connect(self._save_order)
        self._build_progress()
        tesseract.location = self.settings.value("tesseract", "")
        if tesseract.find() is None:
            self.statusBar().showMessage(
                "Tesseract not found, so OCR is off. See Scans > Tesseract location."
            )
        self._apply_theme()
        # Never so narrow that toolbar buttons drop out of sight
        self.setMinimumWidth(self.toolbar.sizeHint().width())
        self._show_selected()

    def _build_toolbar(self):
        toolbar = self.toolbar = QToolBar()
        toolbar.setMovable(False)
        toolbar.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.addToolBar(toolbar)

        self.add_action = QAction("Add PDF", self)
        self.add_action.setShortcut(QKeySequence.StandardKey.Open)
        self.add_action.triggered.connect(self._choose_files)
        toolbar.addAction(self.add_action)

        self.remove_action = QAction("Remove", self)
        self.remove_action.setShortcut(QKeySequence.StandardKey.Delete)
        self.remove_action.setToolTip("Remove from the list. The file stays on disk.")
        self.remove_action.triggered.connect(self._remove_selected)
        toolbar.addAction(self.remove_action)
        toolbar.addSeparator()

        self.merge_action = QAction("Merge", self)
        self.merge_action.setToolTip("Select two or more files with Ctrl+click.")
        self.merge_action.triggered.connect(self._merge)
        self.split_action = QAction("Split", self)
        self.split_action.triggered.connect(lambda: self._page_tool("split", SplitDialog))
        self.extract_action = QAction("Extract", self)
        self.extract_action.triggered.connect(
            lambda: self._page_tool("extract", ExtractDialog)
        )
        self.compare_action = QAction("Compare", self)
        self.compare_action.setToolTip(
            "Select two files with Ctrl+click. The upper one is the older."
        )
        self.compare_action.triggered.connect(self._compare)
        toolbar.addActions([self.merge_action, self.split_action, self.extract_action])
        toolbar.addAction(self.compare_action)
        toolbar.addSeparator()

        self.delete_action = QAction("Delete pages", self)
        self.delete_action.setToolTip("Select pages in the thumbnails first.")
        self.delete_action.triggered.connect(self._delete_pages)
        self.rotate_action = QAction("Rotate", self)
        self.rotate_action.setToolTip("Select pages in the thumbnails first.")
        self.rotate_action.triggered.connect(self._rotate_pages)
        self.blank_action = QAction("Remove blanks", self)
        self.blank_action.setToolTip("Find blank pages and choose which to remove.")
        self.blank_action.triggered.connect(self._find_blanks)
        toolbar.addActions([self.delete_action, self.rotate_action, self.blank_action])
        toolbar.addSeparator()

        menu = QMenu(self)
        for name, dialog_class in EDIT_TOOLS.items():
            action = menu.addAction(LABELS.get(name, name.capitalize()))
            action.triggered.connect(
                lambda _=False, n=name, d=dialog_class: self._edit_tool(n, d)
            )
        self.edit_button = QToolButton()
        self.edit_button.setText("Edit ▾")
        self.edit_button.setMenu(menu)
        self.edit_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        toolbar.addWidget(self.edit_button)

        menu = QMenu(self)
        self.from_pdf_actions = []
        for name, dialog_class in FROM_PDF.items():
            action = menu.addAction(LABELS[name])
            action.triggered.connect(
                lambda _=False, n=name, d=dialog_class: self._page_tool(n, d)
            )
            self.from_pdf_actions.append(action)
        menu.addSeparator()
        for name, dialog_class in TO_PDF.items():
            action = menu.addAction(LABELS[name])
            action.triggered.connect(
                lambda _=False, n=name, d=dialog_class: self._to_pdf_tool(n, d)
            )
        self.convert_button = QToolButton()
        self.convert_button.setText("Convert ▾")
        self.convert_button.setMenu(menu)
        self.convert_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        toolbar.addWidget(self.convert_button)

        menu = QMenu(self)
        self.scan_actions = []
        for name, dialog_class in SCAN_TOOLS.items():
            action = menu.addAction(LABELS[name])
            action.triggered.connect(
                lambda _=False, n=name, d=dialog_class: self._scan_tool(n, d)
            )
            self.scan_actions.append(action)
        menu.addSeparator()
        menu.addAction("Tesseract location...").triggered.connect(self._set_tesseract)
        self.scans_button = QToolButton()
        self.scans_button.setText("Scans ▾")
        self.scans_button.setMenu(menu)
        self.scans_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        toolbar.addWidget(self.scans_button)
        self.excel_action = QAction("To Excel", self)
        self.excel_action.setToolTip(
            "Read invoices and add them to a sheet. Ctrl+click to select several."
        )
        self.excel_action.triggered.connect(self._to_excel)
        toolbar.addAction(self.excel_action)
        toolbar.addSeparator()

        self.save_action = QAction("Save as", self)
        self.save_action.setShortcut(QKeySequence("Ctrl+S"))
        self.save_action.triggered.connect(self._save_as)
        toolbar.addAction(self.save_action)

        self.chat_action = QAction("Chat", self)
        self.chat_action.setCheckable(True)
        self.chat_action.setShortcut(QKeySequence("Ctrl+L"))
        self.chat_action.toggled.connect(self._show_chat)
        toolbar.addAction(self.chat_action)

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        toolbar.addWidget(spacer)

        self.theme_action = QAction(self)
        self.theme_action.triggered.connect(self._switch_theme)
        toolbar.addAction(self.theme_action)

    def _build_progress(self):
        self.progress = QProgressBar()
        self.progress.setFixedWidth(200)
        self.progress.setTextVisible(False)
        self.cancel_button = QPushButton("Cancel")
        self.cancel_button.clicked.connect(self._cancel)
        for widget in (self.progress, self.cancel_button):
            self.statusBar().addPermanentWidget(widget)
            widget.hide()

    def _build_body(self):
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QVBoxLayout(sidebar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        heading = QLabel("Files")
        heading.setObjectName("heading")
        layout.addWidget(heading)

        self.file_list = QListWidget()
        self.file_list.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.file_list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.file_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.file_list.itemSelectionChanged.connect(self._show_selected)
        layout.addWidget(self.file_list)

        self.preview = Preview()

        self.chat_panel = ChatPanel(
            self._chat_files, self.files, self._all_files, self._confirm_step,
            self.chat_history, self.index,
        )
        self.chat_panel.files_made.connect(self._add_made)
        self.chat_panel.busy_changed.connect(self._update_actions)
        self.chat_panel.source_clicked.connect(self.open_source)
        self.chat_panel.setMinimumWidth(300)
        self.chat_panel.hide()

        splitter = self.splitter = QSplitter()
        splitter.addWidget(sidebar)
        splitter.addWidget(self.preview)
        splitter.addWidget(self.chat_panel)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([240, 760, 340])
        splitter.setChildrenCollapsible(False)
        self.setCentralWidget(splitter)

    def _show_chat(self, shown):
        if shown and self.width() < 1280:
            self.resize(1280, self.height())  # room for the preview and the chat
        self.chat_panel.setVisible(shown)
        if shown:
            self.chat_panel.check_setup()

    def _chat_files(self):
        """The selected PDFs, for the chat panel."""
        items = sorted(self.file_list.selectedItems(), key=self.file_list.row)
        return [(i.data(Qt.ItemDataRole.UserRole), i.text()) for i in items]

    def _all_files(self):
        items = map(self.file_list.item, range(self.file_list.count()))
        return [(i.data(Qt.ItemDataRole.UserRole), i.text()) for i in items]

    def _to_excel(self):
        self.chat_action.setChecked(True)  # progress and Stop are in the chat
        self.chat_panel.to_excel(self._chat_files())

    def _confirm_step(self, kind, file_id, pages):
        """What the chat needs from the user: a yes, or files. None means no."""
        if kind == "excel_fields":  # "pages" carries what these screens need
            dialog = FieldsDialog(self, pages)
            return dialog.fields() if dialog.exec() else None
        if kind == "excel_review":
            return review_and_save(self, *pages)
        if kind == "excel_read":
            return read_for_user(self)
        if kind == "ocr_all":
            listed = "\n".join(pages[:15]) + ("\n..." if len(pages) > 15 else "")
            answer = QMessageBox.question(
                self,
                "Run OCR?",
                f"These are scans with no text to read:\n\n{listed}\n\n"
                "Run OCR on them first?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            return True if answer == QMessageBox.StandardButton.Yes else None
        if kind == "image":
            path, _ = QFileDialog.getOpenFileName(
                self, "Choose a picture", "", IMAGE_FILTER
            )
            return [path] if path else None
        if kind == "images":
            paths, _ = QFileDialog.getOpenFileNames(
                self, "Choose pictures", "", IMAGE_FILTER
            )
            return paths or None
        if kind == "text":
            path, _ = QFileDialog.getOpenFileName(
                self, "Choose a text file", "", "Text files (*.txt);;All files (*)"
            )
            return [path] if path else None

        path = self.files.path(file_id)
        if kind == "ocr":
            listed = ", ".join(map(str, pages[:30])) + ("..." if len(pages) > 30 else "")
            word = "Page" if len(pages) == 1 else "Pages"
            answer = QMessageBox.question(
                self,
                "Run OCR?",
                f"{word} {listed} of {path.name} are scans with no text to read.\n\n"
                "Run OCR first? It makes a searchable copy.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            return pages if answer == QMessageBox.StandardButton.Yes else None
        if kind == "delete":
            listed = ", ".join(map(str, pages[:30])) + ("..." if len(pages) > 30 else "")
            word = "page" if len(pages) == 1 else "pages"
            answer = QMessageBox.question(
                self,
                "Delete pages",
                f"Delete {word} {listed} from {path.name}?\n\n"
                "A new PDF is made. The original is not changed.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            return pages if answer == QMessageBox.StandardButton.Yes else None
        try:
            document = open_pdf(path)
        except PdfError as error:
            QMessageBox.warning(self, "Cannot open", f"{path.name}: {error}")
            return None
        dialog = BlankPagesDialog(self, file_id, document, pages)
        document.close()
        return dialog.arguments()["pages"] if dialog.exec() else None

    def _add_made(self, paths):
        """List the files the chat made and show the first of them."""
        self.add_files(paths)
        first = self._find(Path(paths[0]).resolve())
        if first is not None:
            self.file_list.setCurrentItem(
                first, QItemSelectionModel.SelectionFlag.ClearAndSelect
            )

    def open_source(self, path, page):
        """Show the page an answer came from."""
        item = self._find(Path(path))
        if item is None:
            self.add_files([path])  # it was removed, or the app was restarted
            item = self._find(Path(path))
            if item is None:
                return
        elif item.isSelected():
            # Keep the other files selected, so the next question uses them too
            self.file_list.setCurrentItem(
                item, QItemSelectionModel.SelectionFlag.NoUpdate
            )
            self._show_selected()
        else:
            self.file_list.setCurrentItem(
                item, QItemSelectionModel.SelectionFlag.ClearAndSelect
            )
        # The preview needs a moment to lay a new file out before jumping
        QTimer.singleShot(0, lambda: self.preview.go_to(page))

    def _apply_theme(self):
        apply_theme(self.theme)
        other = "Light mode" if self.theme == "dark" else "Dark mode"
        self.theme_action.setText(other)

    def _switch_theme(self):
        self.theme = "light" if self.theme == "dark" else "dark"
        self.settings.setValue("theme", self.theme)
        self._apply_theme()

    def _choose_files(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Add PDF", "", "PDF files (*.pdf);;All files (*)"
        )
        self.add_files(paths)

    def add_files(self, paths):
        errors = []
        for path in paths:
            path = Path(path).resolve()
            item = self._find(path)
            if item is None:
                try:
                    open_pdf(path).close()  # only checks that it opens
                except PdfError as error:
                    errors.append(f"{path.name}: {error}")
                    continue
                item = QListWidgetItem(path.name)
                self.files.add(path)
                item.setData(Qt.ItemDataRole.UserRole, str(path))
                item.setToolTip(str(path))
                self.file_list.addItem(item)
            # Select only this file, so Remove never takes others with it
            self.file_list.setCurrentItem(
                item, QItemSelectionModel.SelectionFlag.ClearAndSelect
            )
        if errors:
            QMessageBox.warning(self, "Could not add", "\n".join(errors))

    def _find(self, path):
        for row in range(self.file_list.count()):
            item = self.file_list.item(row)
            stored = item.data(Qt.ItemDataRole.UserRole)
            if os.path.normcase(stored) == os.path.normcase(path):
                return item
        return None

    def _remove_selected(self):
        # Only takes the entry off the list. The file on disk is not touched.
        removed = []
        for item in self.file_list.selectedItems():
            removed.append(item.data(Qt.ItemDataRole.UserRole))
            self.file_list.takeItem(self.file_list.row(item))
        self._show_selected()
        for path in removed:
            self.chat_panel.forget(path)

    def _show_selected(self):
        self._update_actions()
        item = self._shown_item()
        if item is None:
            self.preview.clear()
        else:
            self.preview.show_file(item.data(Qt.ItemDataRole.UserRole))

    def _shown_item(self):
        """The selected file that the preview shows."""
        selected = self.file_list.selectedItems()
        if not selected:
            return None
        current = self.file_list.currentItem()
        return current if current in selected else selected[0]

    def _update_actions(self):
        count = len(self.file_list.selectedItems())
        idle = self.runner is None
        self.add_action.setEnabled(idle)
        # Not while a question may be reading or indexing the file
        answering = self.chat_panel.worker is not None
        self.remove_action.setEnabled(idle and count > 0 and not answering)
        self.merge_action.setEnabled(idle and count >= 2)
        self.compare_action.setEnabled(idle and count == 2)
        for action in (
            self.split_action,
            self.extract_action,
            self.blank_action,
            self.save_action,
        ):
            action.setEnabled(idle and count == 1)

        self.edit_button.setEnabled(idle and count == 1)
        self.convert_button.setEnabled(idle)
        self.scans_button.setEnabled(idle)
        self.excel_action.setEnabled(idle and count > 0 and not answering)
        for action in self.from_pdf_actions + self.scan_actions:
            action.setEnabled(idle and count == 1)

        # While a new order is unsaved, page numbers would be confusing
        thumbnails = self.preview.thumbnails
        chosen = bool(thumbnails.selectedItems()) and not thumbnails.is_reordered()
        for action in (self.delete_action, self.rotate_action):
            action.setEnabled(idle and count == 1 and chosen)
        self.preview.save_order_button.setEnabled(idle)
        thumbnails.setDragEnabled(idle)

    def _merge(self):
        items = sorted(self.file_list.selectedItems(), key=self.file_list.row)
        files = [
            (self.files.add(item.data(Qt.ItemDataRole.UserRole)), item.text())
            for item in items
        ]
        dialog = MergeDialog(self, files)
        if dialog.exec():
            self._run_tool("merge", dialog.arguments())

    def _compare(self):
        items = sorted(self.file_list.selectedItems(), key=self.file_list.row)
        old, new = [self.files.add(i.data(Qt.ItemDataRole.UserRole)) for i in items]
        self._run_tool("compare", {"file_id": old, "other_id": new})

    def _page_tool(self, name, dialog_class):
        item = self._shown_item()
        path = item.data(Qt.ItemDataRole.UserRole)
        try:
            document = open_pdf(path)
        except PdfError as error:
            QMessageBox.warning(self, "Cannot open", f"{item.text()}: {error}")
            return
        pages = document.pageCount()
        document.close()
        dialog = dialog_class(self, self.files.add(path), item.text(), pages)
        if dialog.exec():
            self._run_tool(name, dialog.arguments())

    def _edit_tool(self, name, dialog_class):
        item = self._shown_item()
        path = item.data(Qt.ItemDataRole.UserRole)
        file_id = self.files.add(path)
        try:
            document = open_pdf(path)
            pages = document.pageCount()
            document.close()
            # The metadata form starts with the current values
            extra = self.files.add
            if name == "metadata":
                extra = read_metadata(self.files, file_id)
        except (PdfError, ToolError) as error:
            QMessageBox.warning(self, "Cannot open", f"{item.text()}: {error}")
            return
        dialog = dialog_class(self, file_id, item.text(), pages, extra)
        if dialog.exec():
            self._run_tool(name, dialog.arguments())

    def _scan_tool(self, name, dialog_class):
        item = self._shown_item()
        file_id = self._shown_id()
        if dialog_class is None:
            self._run_tool(name, {"file_id": file_id})
            return
        try:
            languages = tesseract.languages()
        except tesseract.TesseractError as error:
            QMessageBox.warning(self, LABELS[name], str(error))
            return
        try:
            document = open_pdf(item.data(Qt.ItemDataRole.UserRole))
        except PdfError as error:
            QMessageBox.warning(self, "Cannot open", f"{item.text()}: {error}")
            return
        pages = document.pageCount()
        document.close()
        dialog = dialog_class(self, file_id, item.text(), pages, languages)
        if dialog.exec():
            self._run_tool(name, dialog.arguments())

    def _set_tesseract(self):
        dialog = TesseractDialog(self)
        if dialog.exec():
            tesseract.location = dialog.program.path
            self.settings.setValue("tesseract", tesseract.location)
            found = tesseract.find()
            self.statusBar().showMessage(
                f"Using {found}" if found else "Tesseract not found, so OCR is off"
            )

    def _to_pdf_tool(self, name, dialog_class):
        dialog = dialog_class(self, self.files.add)
        if dialog.exec():
            self._run_tool(name, dialog.arguments())

    def _shown_id(self):
        return self.files.add(self._shown_item().data(Qt.ItemDataRole.UserRole))

    def _delete_pages(self):
        pages = self.preview.thumbnails.selected_pages()
        self._run_tool("delete", {"file_id": self._shown_id(), "pages": pages})

    def _rotate_pages(self):
        pages = self.preview.thumbnails.selected_pages()
        dialog = RotateDialog(self, self._shown_id(), pages)
        if dialog.exec():
            self._run_tool("rotate", dialog.arguments())

    def _save_order(self):
        order = self.preview.thumbnails.order()
        self._run_tool("reorder", {"file_id": self._shown_id(), "order": order})

    def _find_blanks(self):
        file_id = self._shown_id()
        label = LABELS["remove_blank"]
        finder = BlankFinder(self.files, file_id, self)
        finder.succeeded.connect(lambda pages: self._blanks_found(file_id, pages))
        finder.failed.connect(lambda message: self._tool_failed(label, message))
        self._start(finder, "Looking for blank pages...")

    def _blanks_found(self, file_id, pages):
        self._finish_runner()
        if not pages:
            self.statusBar().showMessage("No blank pages found")
            return
        self.statusBar().clearMessage()
        path = self.files.path(file_id)
        try:
            document = open_pdf(path)
        except PdfError as error:
            QMessageBox.warning(self, "Cannot open", f"{path.name}: {error}")
            return
        dialog = BlankPagesDialog(self, file_id, document, pages)
        document.close()
        if dialog.exec():
            self._run_tool("remove_blank", dialog.arguments())

    def _run_tool(self, name, arguments):
        label = LABELS.get(name, name.capitalize())
        runner = ToolRunner(TOOLS[name], self.files, arguments, self)
        if name == "detect_scans":
            runner.succeeded.connect(lambda found: self._show_note(label, found.note))
        elif name == "compare":
            runner.succeeded.connect(lambda found: self._show_report(label, found.note))
        elif name in FROM_PDF or name == "run_ocr":  # these files are not opened
            folder = arguments["folder"]
            runner.succeeded.connect(lambda ids: self._files_saved(label, folder, ids))
        elif name == "compress":
            source = self.files.path(arguments["file_id"])
            runner.succeeded.connect(lambda ids: self._compress_done(source, ids))
        else:
            runner.succeeded.connect(lambda ids: self._tool_done(label, ids))
        runner.failed.connect(lambda message: self._tool_failed(label, message))
        runner.cancelled.connect(lambda: self._tool_cancelled(label))
        runner.progress.connect(self._show_progress)
        self._start(runner, f"Running {label}...")
        if TOOLS[name].slow:
            self.progress.setRange(0, 0)  # moving bar until the first page
            self.progress.show()
            self.cancel_button.setEnabled(True)
            self.cancel_button.show()

    def _start(self, runner, message):
        self.runner = runner
        self._update_actions()
        self.statusBar().showMessage(message)
        runner.start()

    def _show_progress(self, number, total):
        if self.runner is None or self.runner.job.cancelled:
            return
        self.progress.setRange(0, total)
        self.progress.setValue(number - 1)
        self.statusBar().showMessage(f"Page {number} of {total}")

    def _cancel(self):
        if self.runner is not None:
            self.runner.job.cancel()
            self.cancel_button.setEnabled(False)
            self.statusBar().showMessage("Cancelling...")

    def _tool_cancelled(self, label):
        self._finish_runner()
        self.statusBar().showMessage(f"{label} cancelled. No file was made.")

    def _show_note(self, label, note):
        self._finish_runner()
        self.statusBar().showMessage(f"{label} finished")
        QMessageBox.information(self, label, note)

    def _show_report(self, label, report):
        self._finish_runner()
        self.statusBar().showMessage(f"{label} finished")
        ReportDialog(self, label, report).exec()

    def _finish_runner(self):
        self.progress.hide()
        self.cancel_button.hide()
        self.runner.wait()
        self.runner.deleteLater()
        self.runner = None
        self._update_actions()

    def _tool_done(self, label, file_ids):
        self._finish_runner()
        paths = [self.files.path(file_id) for file_id in file_ids]
        self.add_files(paths)
        first = self._find(paths[0])  # show the first new file
        if first is not None:
            self.file_list.setCurrentItem(
                first, QItemSelectionModel.SelectionFlag.ClearAndSelect
            )
        names = paths[0].name if len(paths) == 1 else f"{len(paths)} files"
        self.statusBar().showMessage(f"{label} made {names}")
        if note := getattr(file_ids, "note", ""):
            QMessageBox.information(self, label, note)

    def _files_saved(self, label, folder, results):
        self._finish_runner()
        count = len(results)
        what = self.files.path(results[0]).name if count == 1 else f"{count} files"
        self.statusBar().showMessage(f"{label} saved {what}")
        message = f"Saved {what} in:\n{Path(folder)}"
        if results.note:
            message += f"\n\n{results.note}"
        QMessageBox.information(self, label, message)

    def _compress_done(self, source, file_ids):
        before = _size_text(source.stat().st_size)
        if not file_ids:
            self._finish_runner()
            self.statusBar().showMessage("Compress: no smaller file was possible")
            QMessageBox.information(
                self,
                "Compress",
                f"{source.name} is {before} and could not be made smaller.\n"
                "No new file was made.",
            )
            return
        size = self.files.path(file_ids[0]).stat().st_size
        saved = 100 - 100 * size / source.stat().st_size
        self._tool_done("Compress", file_ids)
        QMessageBox.information(
            self,
            "Compress",
            f"Before: {before}\nAfter: {_size_text(size)} ({saved:.0f}% smaller)",
        )

    def _tool_failed(self, label, message):
        self._finish_runner()
        self.statusBar().showMessage(f"{label} did not finish")
        QMessageBox.warning(self, label, message)

    def _save_as(self):
        source = Path(self._shown_item().data(Qt.ItemDataRole.UserRole))
        target, _ = QFileDialog.getSaveFileName(
            self, "Save as", str(Path.home() / source.name), "PDF files (*.pdf)"
        )
        if target:
            self.save_copy(source, Path(target))

    def save_copy(self, source, target):
        if target.suffix.lower() != ".pdf":
            target = target.with_name(target.name + ".pdf")
        # Files the app has opened or made are never written over
        if self.files.knows(target):
            QMessageBox.warning(
                self, "Save as", "That file is in use here. Choose another name."
            )
            return
        try:
            shutil.copyfile(source, target)
        except OSError as error:
            QMessageBox.warning(self, "Save as", f"Could not save: {error.strerror}.")
            return
        self.statusBar().showMessage(f"Saved {target.name}")

    def closeEvent(self, event):
        self.chat_panel.shut_down()
        if self.runner is not None:
            if hasattr(self.runner, "job"):
                self.runner.job.cancel()  # a long OCR run should not hold us up
            self.runner.wait()  # let the tool finish writing its file
        super().closeEvent(event)


def _size_text(size):
    if size < 1024 * 1024:
        return f"{size / 1024:.1f} KB"
    return f"{size / (1024 * 1024):.2f} MB"
