import os
from pathlib import Path

from PySide6.QtCore import QItemSelectionModel, QSettings, Qt
from PySide6.QtGui import QAction, QColor, QKeySequence, QPalette
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFileDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QSizePolicy,
    QSplitter,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from core.pdf_file import PdfError, open_pdf
from ui.preview import Preview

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
        QToolButton {{ padding: 6px 12px; border: none; border-radius: 4px; }}
        QToolButton:hover {{ background: {border}; }}
        QToolButton:disabled {{ color: {muted}; }}
        QListWidget {{ background: {panel}; border: none;
                       border-right: 1px solid {border}; padding: 6px; outline: 0; }}
        QListWidget::item {{ padding: 8px; border-radius: 4px; }}
        QListWidget::item:selected {{ background: {highlight}; color: #ffffff; }}
        QSplitter::handle {{ background: {border}; width: 1px; }}
        QLabel#heading {{ color: {muted}; padding: 10px 14px 4px 14px; }}
        QWidget#sidebar {{ background: {panel}; }}
        QWidget#previewBar {{ border-bottom: 1px solid {border}; }}
        QPdfView {{ border: none; }}
    """)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("PDFicient")
        self.resize(1000, 680)

        self.settings = QSettings()
        self.theme = self.settings.value("theme", "dark")
        if self.theme not in THEMES:
            self.theme = "dark"

        self._build_toolbar()
        self._build_body()
        self._apply_theme()
        self._show_selected()

    def _build_toolbar(self):
        toolbar = QToolBar()
        toolbar.setMovable(False)
        toolbar.setContextMenuPolicy(Qt.ContextMenuPolicy.PreventContextMenu)
        self.addToolBar(toolbar)

        add = QAction("Add PDF", self)
        add.setShortcut(QKeySequence.StandardKey.Open)
        add.triggered.connect(self._choose_files)
        toolbar.addAction(add)

        self.remove_action = QAction("Remove", self)
        self.remove_action.setShortcut(QKeySequence.StandardKey.Delete)
        self.remove_action.setToolTip("Remove from the list. The file stays on disk.")
        self.remove_action.triggered.connect(self._remove_selected)
        toolbar.addAction(self.remove_action)

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        toolbar.addWidget(spacer)

        self.theme_action = QAction(self)
        self.theme_action.triggered.connect(self._switch_theme)
        toolbar.addAction(self.theme_action)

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

        splitter = QSplitter()
        splitter.addWidget(sidebar)
        splitter.addWidget(self.preview)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([240, 760])
        splitter.setChildrenCollapsible(False)
        self.setCentralWidget(splitter)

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
        for item in self.file_list.selectedItems():
            self.file_list.takeItem(self.file_list.row(item))
        self._show_selected()

    def _show_selected(self):
        selected = self.file_list.selectedItems()
        self.remove_action.setEnabled(bool(selected))
        if not selected:
            self.preview.clear()
            return
        item = self.file_list.currentItem()
        if item not in selected:
            item = selected[0]
        self.preview.show_file(item.data(Qt.ItemDataRole.UserRole))
