"""The small window each tool opens to ask for its settings.

Each dialog has arguments(), which gives the input for the tool.
"""
from pathlib import Path
from typing import get_args

from PySide6.QtCore import QSettings, QSize, QStandardPaths, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QCheckBox,
    QAbstractItemView,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core import tesseract
from tools.base import Position


IMAGE_FILTER = (
    "Images (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp);;All files (*)"
)


class ToolDialog(QDialog):
    def __init__(self, parent, title, action):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(380)
        self.body = QVBoxLayout()

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        buttons.addButton(action, QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addLayout(self.body)
        layout.addWidget(buttons)


class ReportDialog(QDialog):
    """Shows a long result as plain text that can be copied."""

    def __init__(self, parent, title, text):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(640, 480)
        layout = QVBoxLayout(self)
        self.text = QPlainTextEdit(text)
        self.text.setReadOnly(True)
        layout.addWidget(self.text)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class MergeDialog(ToolDialog):
    def __init__(self, parent, files):
        """files is a list of (file ID, name) pairs."""
        super().__init__(parent, "Merge", "Merge")
        self.body.addWidget(QLabel("Files are joined from top to bottom."))

        self.list = QListWidget()
        for file_id, name in files:
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, file_id)
            self.list.addItem(item)
        self.list.setCurrentRow(0)
        self.body.addWidget(self.list)

        row = QHBoxLayout()
        self.up_button = QPushButton("Move up")
        self.up_button.clicked.connect(lambda: self._move(-1))
        self.down_button = QPushButton("Move down")
        self.down_button.clicked.connect(lambda: self._move(1))
        row.addWidget(self.up_button)
        row.addWidget(self.down_button)
        row.addStretch()
        self.body.addLayout(row)

    def _move(self, step):
        row = self.list.currentRow()
        new_row = row + step
        if row < 0 or not 0 <= new_row < self.list.count():
            return
        item = self.list.takeItem(row)
        self.list.insertItem(new_row, item)
        self.list.setCurrentRow(new_row)

    def arguments(self):
        rows = range(self.list.count())
        return {
            "file_ids": [self.list.item(r).data(Qt.ItemDataRole.UserRole) for r in rows]
        }


class SplitDialog(ToolDialog):
    def __init__(self, parent, file_id, name, page_count):
        super().__init__(parent, "Split", "Split")
        self.file_id = file_id
        self.body.addWidget(_file_label(name, page_count))

        self.by_ranges = QRadioButton("By page ranges, one file for each")
        self.by_ranges.setChecked(True)
        self.ranges = QLineEdit()
        self.ranges.setPlaceholderText("1-3, 4-6")
        self.by_count = QRadioButton("Every this many pages")
        self.count = QSpinBox()
        self.count.setRange(1, page_count)

        for widget in (self.by_ranges, self.ranges, self.by_count, self.count):
            self.body.addWidget(widget)
        self.by_ranges.toggled.connect(self._enable_choice)
        self._enable_choice()
        self.ranges.setFocus()

    def _enable_choice(self):
        self.ranges.setEnabled(self.by_ranges.isChecked())
        self.count.setEnabled(self.by_count.isChecked())

    def arguments(self):
        if self.by_ranges.isChecked():
            return {"file_id": self.file_id, "ranges": self.ranges.text()}
        return {"file_id": self.file_id, "every": self.count.value()}


class ExtractDialog(ToolDialog):
    def __init__(self, parent, file_id, name, page_count):
        super().__init__(parent, "Extract pages", "Extract")
        self.file_id = file_id
        self.body.addWidget(_file_label(name, page_count))
        self.body.addWidget(QLabel("Pages to copy, in the order you want them"))
        self.pages = QLineEdit()
        self.pages.setPlaceholderText("1,3,5-8")
        self.body.addWidget(self.pages)
        self.pages.setFocus()

    def arguments(self):
        return {"file_id": self.file_id, "pages": self.pages.text()}


class RotateDialog(ToolDialog):
    def __init__(self, parent, file_id, pages):
        super().__init__(parent, "Rotate pages", "Rotate")
        self.file_id = file_id
        self.pages = pages
        label = QLabel("Turn " + _page_list(pages))
        label.setWordWrap(True)
        self.body.addWidget(label)
        self.angle = QComboBox()
        self.angle.addItem("90° to the right", 90)
        self.angle.addItem("180°", 180)
        self.angle.addItem("90° to the left", 270)
        self.body.addWidget(self.angle)

    def arguments(self):
        return {
            "file_id": self.file_id,
            "pages": self.pages,
            "angle": self.angle.currentData(),
        }


class BlankPagesDialog(ToolDialog):
    """Shows the pages that look blank. Only ticked pages are removed."""

    def __init__(self, parent, file_id, document, pages):
        super().__init__(parent, "Remove blank pages", "Remove ticked pages")
        self.file_id = file_id
        label = QLabel("These pages look blank. Untick any you want to keep.")
        label.setWordWrap(True)
        self.body.addWidget(label)

        self.list = QListWidget()
        self.list.setIconSize(QSize(90, 120))
        self.list.setMinimumHeight(300)
        for number in pages:
            item = QListWidgetItem(_page_image(document, number - 1), f"Page {number}")
            item.setData(Qt.ItemDataRole.UserRole, number)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.list.addItem(item)
        self.body.addWidget(self.list)

    def arguments(self):
        items = [self.list.item(row) for row in range(self.list.count())]
        return {
            "file_id": self.file_id,
            "pages": [
                item.data(Qt.ItemDataRole.UserRole)
                for item in items
                if item.checkState() == Qt.CheckState.Checked
            ],
        }


def _page_image(document, index):
    size = document.pagePointSize(index).toSize()
    size.scale(90, 120, Qt.AspectRatioMode.KeepAspectRatio)
    pixmap = QPixmap(size)
    pixmap.fill(QColor("white"))
    painter = QPainter(pixmap)
    painter.drawImage(0, 0, document.render(index, size))
    painter.setPen(QColor("#a8abb0"))
    painter.drawRect(pixmap.rect().adjusted(0, 0, -1, -1))
    painter.end()
    icon = QIcon(pixmap)
    icon.addPixmap(pixmap, QIcon.Mode.Selected)
    return icon


def _page_list(pages):
    word = "page " if len(pages) == 1 else "pages "
    return word + ", ".join(str(number) for number in pages)


def _file_label(name, page_count):
    word = "page" if page_count == 1 else "pages"
    label = QLabel(f"{name}: {page_count} {word}")
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label


class EditDialog(ToolDialog):
    """A form for one of the Edit tools."""

    def __init__(self, parent, title, action, file_id, name, page_count):
        super().__init__(parent, title, action)
        self.file_id = file_id
        self.body.addWidget(_file_label(name, page_count))
        self.form = QFormLayout()
        self.body.addLayout(self.form)

    def add_pages_box(self):
        self.pages = QLineEdit("all")
        self.pages.setToolTip('"all", or page numbers like 1,3,5-8')
        self.form.addRow("Pages", self.pages)


class WatermarkDialog(EditDialog):
    def __init__(self, parent, file_id, name, page_count, add_file):
        super().__init__(parent, "Watermark", "Add watermark", file_id, name, page_count)
        self.add_file = add_file
        self.kind = QComboBox()
        self.kind.addItems(["Text", "Image"])
        self.text = QLineEdit("CONFIDENTIAL")
        self.colour = ColourButton("#808080")
        self.image = ImagePicker()
        self.position = _position_box("center")
        self.size = _number_box(1, 100, 60, "% of page width")
        self.opacity = _number_box(1, 100, 30, "%")
        self.angle = _number_box(-360, 360, 45, "°")

        for label, widget in (
            ("Type", self.kind), ("Text", self.text), ("Colour", self.colour),
            ("Image", self.image), ("Position", self.position), ("Size", self.size),
            ("Opacity", self.opacity), ("Rotation", self.angle),
        ):
            self.form.addRow(label, widget)
        self.add_pages_box()
        self.kind.currentIndexChanged.connect(self._show_kind)
        self._show_kind()

    def _show_kind(self):
        text = self.kind.currentText() == "Text"
        self.form.setRowVisible(self.text, text)
        self.form.setRowVisible(self.colour, text)
        self.form.setRowVisible(self.image, not text)

    def arguments(self):
        text = self.kind.currentText() == "Text"
        path = "" if text else self.image.path
        return {
            "file_id": self.file_id,
            "text": self.text.text() if text else "",
            "image_id": self.add_file(path) if path else "",
            "colour": self.colour.colour,
            "position": self.position.currentData(),
            "size": self.size.value(),
            "opacity": self.opacity.value(),
            "angle": self.angle.value(),
            "pages": self.pages.text(),
        }


class PageNumbersDialog(EditDialog):
    def __init__(self, parent, file_id, name, page_count, add_file):
        super().__init__(
            parent, "Page numbers", "Add numbers", file_id, name, page_count
        )
        self.position = _position_box("bottom center")
        self.start = QSpinBox()
        self.start.setRange(0, 999999)
        self.start.setValue(1)
        self.style = QComboBox()
        self.style.addItem("1", "number")
        self.style.addItem("Page 1 of 10", "page_of")
        self.font_size = _number_box(4, 200, 11, " pt")
        self.form.addRow("Position", self.position)
        self.form.addRow("Start at", self.start)
        self.form.addRow("Format", self.style)
        self.form.addRow("Font size", self.font_size)
        self.add_pages_box()

    def arguments(self):
        return {
            "file_id": self.file_id,
            "position": self.position.currentData(),
            "start": self.start.value(),
            "style": self.style.currentData(),
            "font_size": self.font_size.value(),
            "pages": self.pages.text(),
        }


class AddTextDialog(EditDialog):
    def __init__(self, parent, file_id, name, page_count, add_file):
        super().__init__(parent, "Add text", "Add text", file_id, name, page_count)
        self.text = QPlainTextEdit()
        self.text.setFixedHeight(80)
        self.text.setTabChangesFocus(True)
        self.position = _position_box("top left")
        self.font_size = _number_box(4, 200, 12, " pt")
        self.colour = ColourButton("#000000")
        self.form.addRow("Text", self.text)
        self.form.addRow("Position", self.position)
        self.form.addRow("Font size", self.font_size)
        self.form.addRow("Colour", self.colour)
        self.add_pages_box()
        self.text.setFocus()

    def arguments(self):
        return {
            "file_id": self.file_id,
            "text": self.text.toPlainText(),
            "position": self.position.currentData(),
            "font_size": self.font_size.value(),
            "colour": self.colour.colour,
            "pages": self.pages.text(),
        }


class AddImageDialog(EditDialog):
    def __init__(self, parent, file_id, name, page_count, add_file):
        super().__init__(parent, "Add image", "Add image", file_id, name, page_count)
        self.add_file = add_file
        self.image = ImagePicker()
        self.position = _position_box("bottom right")
        self.width_box = _number_box(1, 100, 30, "% of page width")
        self.keep = QCheckBox("Keep proportions")
        self.keep.setChecked(True)
        self.height_box = _number_box(1, 100, 20, "% of page height")
        self.form.addRow("Image", self.image)
        self.form.addRow("Position", self.position)
        self.form.addRow("Width", self.width_box)
        self.form.addRow("", self.keep)
        self.form.addRow("Height", self.height_box)
        self.add_pages_box()
        self.keep.toggled.connect(lambda on: self.height_box.setEnabled(not on))
        self.height_box.setEnabled(False)

    def arguments(self):
        path = self.image.path
        return {
            "file_id": self.file_id,
            "image_id": self.add_file(path) if path else "",
            "position": self.position.currentData(),
            "width": self.width_box.value(),
            "keep_proportions": self.keep.isChecked(),
            "height": self.height_box.value(),
            "pages": self.pages.text(),
        }


class MetadataDialog(EditDialog):
    def __init__(self, parent, file_id, name, page_count, current):
        super().__init__(parent, "Metadata", "Save details", file_id, name, page_count)
        self.fields = {}
        for field in ("title", "author", "subject"):
            self.fields[field] = QLineEdit(current[field])
            self.form.addRow(field.capitalize(), self.fields[field])

    def arguments(self):
        values = {name: box.text() for name, box in self.fields.items()}
        return {"file_id": self.file_id, **values}


class CompressDialog(EditDialog):
    def __init__(self, parent, file_id, name, page_count, add_file):
        super().__init__(parent, "Compress", "Compress", file_id, name, page_count)
        self.level = QComboBox()
        self.level.addItem("Low: best picture quality", "low")
        self.level.addItem("Medium", "medium")
        self.level.addItem("High: smallest file", "high")
        self.level.setCurrentIndex(1)
        self.form.addRow("Level", self.level)

    def arguments(self):
        return {"file_id": self.file_id, "level": self.level.currentData()}


class ColourButton(QPushButton):
    def __init__(self, colour):
        super().__init__()
        self.clicked.connect(self._choose)
        self._set(colour)

    def _set(self, colour):
        self.colour = colour
        swatch = QPixmap(14, 14)
        swatch.fill(QColor(colour))
        self.setIcon(QIcon(swatch))
        self.setText(colour)

    def _choose(self):
        chosen = QColorDialog.getColor(QColor(self.colour), self)
        if chosen.isValid():
            self._set(chosen.name())


class FilePicker(QWidget):
    def __init__(self, title, file_filter, placeholder):
        super().__init__()
        self.path = ""
        self.title = title
        self.file_filter = file_filter
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.name = QLineEdit()
        self.name.setReadOnly(True)
        self.name.setPlaceholderText(placeholder)
        button = QPushButton("Choose...")
        button.setAutoDefault(False)
        button.clicked.connect(self._choose)
        row.addWidget(self.name)
        row.addWidget(button)

    def _choose(self):
        path, _ = QFileDialog.getOpenFileName(self, self.title, "", self.file_filter)
        if path:
            self.path = path
            self.name.setText(path)
            self.name.setToolTip(path)


class ImagePicker(FilePicker):
    def __init__(self):
        super().__init__("Choose an image", IMAGE_FILTER, "No image chosen")


def _position_box(default):
    box = QComboBox()
    for position in get_args(Position):
        box.addItem(position.replace("center", "centre").capitalize(), position)
    box.setCurrentIndex(box.findData(default))
    return box


def _number_box(low, high, value, suffix):
    box = QDoubleSpinBox()
    box.setDecimals(0)
    box.setRange(low, high)
    box.setValue(value)
    box.setSuffix(suffix if suffix.startswith((" ", "°", "%")) else " " + suffix)
    return box


class FormDialog(ToolDialog):
    """A dialog laid out as rows of labelled boxes."""

    def __init__(self, parent, title, action, heading=None):
        super().__init__(parent, title, action)
        if heading is not None:
            self.body.addWidget(heading)
        self.form = QFormLayout()
        self.body.addLayout(self.form)


class PdfToImagesDialog(FormDialog):
    def __init__(self, parent, file_id, name, page_count):
        label = _file_label(name, page_count)
        super().__init__(parent, "PDF to images", "Save images", label)
        self.file_id = file_id
        self.format = QComboBox()
        self.format.addItem("PNG", "png")
        self.format.addItem("JPEG", "jpeg")
        self.dpi = QSpinBox()
        self.dpi.setRange(36, 600)
        self.dpi.setValue(150)
        self.pages = QLineEdit("all")
        self.folder = FolderPicker()
        self.form.addRow("Format", self.format)
        self.form.addRow("DPI", self.dpi)
        self.form.addRow("Pages", self.pages)
        self.form.addRow("Save in", self.folder)

    def arguments(self):
        return {
            "file_id": self.file_id,
            "format": self.format.currentData(),
            "dpi": self.dpi.value(),
            "pages": self.pages.text(),
            "folder": self.folder.path,
        }


class ExtractTextDialog(FormDialog):
    def __init__(self, parent, file_id, name, page_count):
        label = _file_label(name, page_count)
        super().__init__(parent, "Extract text", "Save text", label)
        self.file_id = file_id
        self.pages = QLineEdit("all")
        self.folder = FolderPicker()
        self.form.addRow("Pages", self.pages)
        self.form.addRow("Save in", self.folder)

    def arguments(self):
        return {
            "file_id": self.file_id,
            "pages": self.pages.text(),
            "folder": self.folder.path,
        }


class ImagesToPdfDialog(FormDialog):
    def __init__(self, parent, add_file):
        super().__init__(parent, "Images to PDF", "Make PDF")
        self.add_file = add_file
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setMinimumHeight(160)
        self.form.addRow(self.list)

        row = QHBoxLayout()
        for text, action in (
            ("Add images...", self._choose),
            ("Remove", lambda: self.list.takeItem(self.list.currentRow())),
            ("Move up", lambda: self._move(-1)),
            ("Move down", lambda: self._move(1)),
        ):
            button = QPushButton(text)
            button.setAutoDefault(False)
            button.clicked.connect(action)
            row.addWidget(button)
        self.form.addRow(row)

        self.page_size = QComboBox()
        self.page_size.addItem("A4", "a4")
        self.page_size.addItem("Letter", "letter")
        self.page_size.addItem("Same as each image", "image")
        self.orientation = QComboBox()
        self.orientation.addItem("Match each image", "auto")
        self.orientation.addItem("Portrait", "portrait")
        self.orientation.addItem("Landscape", "landscape")
        self.form.addRow("Page size", self.page_size)
        self.form.addRow("Orientation", self.orientation)
        self.page_size.currentIndexChanged.connect(
            lambda: self.orientation.setEnabled(self.page_size.currentData() != "image")
        )

    def add_images(self, paths):
        for path in paths:
            item = QListWidgetItem(Path(path).name)
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            item.setToolTip(str(path))
            self.list.addItem(item)
        if self.list.currentRow() < 0 and self.list.count():
            self.list.setCurrentRow(0)

    def _choose(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Add images", "", IMAGE_FILTER)
        self.add_images(paths)

    def _move(self, step):
        row = self.list.currentRow()
        new_row = row + step
        if row < 0 or not 0 <= new_row < self.list.count():
            return
        self.list.insertItem(new_row, self.list.takeItem(row))
        self.list.setCurrentRow(new_row)

    def arguments(self):
        items = [self.list.item(row) for row in range(self.list.count())]
        return {
            "image_ids": [
                self.add_file(item.data(Qt.ItemDataRole.UserRole)) for item in items
            ],
            "page_size": self.page_size.currentData(),
            "orientation": self.orientation.currentData(),
        }


class TextToPdfDialog(FormDialog):
    def __init__(self, parent, add_file):
        super().__init__(parent, "Text to PDF", "Make PDF")
        self.add_file = add_file
        self.source = QComboBox()
        self.source.addItems(["Pasted text", "Text file"])
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Type or paste text here")
        self.text.setMinimumHeight(160)
        self.text.setTabChangesFocus(True)
        self.file = FilePicker(
            "Choose a text file", "Text files (*.txt);;All files (*)", "No file chosen"
        )
        self.page_size = QComboBox()
        self.page_size.addItem("A4", "a4")
        self.page_size.addItem("Letter", "letter")
        self.orientation = QComboBox()
        self.orientation.addItem("Portrait", "portrait")
        self.orientation.addItem("Landscape", "landscape")
        self.margin = _number_box(0, 60, 20, " mm")
        self.font_size = _number_box(6, 72, 11, " pt")
        for label, widget in (
            ("Source", self.source), ("Text", self.text), ("File", self.file),
            ("Page size", self.page_size), ("Orientation", self.orientation),
            ("Margins", self.margin), ("Font size", self.font_size),
        ):
            self.form.addRow(label, widget)
        self.source.currentIndexChanged.connect(self._show_source)
        self._show_source()

    def _show_source(self):
        pasted = self.source.currentIndex() == 0
        self.form.setRowVisible(self.text, pasted)
        self.form.setRowVisible(self.file, not pasted)

    def arguments(self):
        pasted = self.source.currentIndex() == 0
        path = "" if pasted else self.file.path
        # An unchosen file gets an ID that does not exist, so the tool says so
        file_id = "" if pasted else (self.add_file(path) if path else "none")
        return {
            "text": self.text.toPlainText() if pasted else "",
            "file_id": file_id,
            "page_size": self.page_size.currentData(),
            "orientation": self.orientation.currentData(),
            "margin": self.margin.value(),
            "font_size": self.font_size.value(),
        }


class FolderPicker(QWidget):
    """Chooses a folder. Starts at the last one used, or Downloads."""

    def __init__(self):
        super().__init__()
        downloads = QStandardPaths.writableLocation(
            QStandardPaths.StandardLocation.DownloadLocation
        )
        self.path = QSettings().value("folder", downloads)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.name = QLineEdit(self.path)
        self.name.setReadOnly(True)
        self.name.setToolTip(self.path)
        button = QPushButton("Choose...")
        button.setAutoDefault(False)
        button.clicked.connect(self._choose)
        row.addWidget(self.name)
        row.addWidget(button)

    def _choose(self):
        path = QFileDialog.getExistingDirectory(self, "Save in", self.path)
        if path:
            self.path = path
            self.name.setText(path)
            self.name.setToolTip(path)
            QSettings().setValue("folder", path)


class RunOcrDialog(FormDialog):
    def __init__(self, parent, file_id, name, page_count, languages):
        label = _file_label(name, page_count)
        super().__init__(parent, "Run OCR", "Read text", label)
        self.file_id = file_id
        self.language = _language_box(languages)
        self.pages = QLineEdit("all")
        self.folder = FolderPicker()
        self.form.addRow("Language", self.language)
        self.form.addRow("Pages", self.pages)
        self.form.addRow("Save in", self.folder)

    def arguments(self):
        return {
            "file_id": self.file_id,
            "language": self.language.currentData(),
            "pages": self.pages.text(),
            "folder": self.folder.path,
        }


class SearchableDialog(FormDialog):
    def __init__(self, parent, file_id, name, page_count, languages):
        label = _file_label(name, page_count)
        super().__init__(parent, "Make searchable PDF", "Make searchable", label)
        self.file_id = file_id
        self.language = _language_box(languages)
        self.pages = QLineEdit("all")
        self.form.addRow("Language", self.language)
        self.form.addRow("Pages", self.pages)
        note = QLabel("Only scanned pages among these are read.")
        note.setWordWrap(True)
        self.body.addWidget(note)

    def arguments(self):
        return {
            "file_id": self.file_id,
            "language": self.language.currentData(),
            "pages": self.pages.text(),
        }


class TesseractDialog(FormDialog):
    """The setting that says where tesseract.exe is."""

    def __init__(self, parent):
        super().__init__(parent, "Tesseract location", "Save")
        self.program = FilePicker(
            "Find tesseract.exe", "Programs (*.exe)", "Found automatically"
        )
        self.program.path = tesseract.location
        self.program.name.setText(tesseract.location)
        automatic = QPushButton("Find automatically")
        automatic.setAutoDefault(False)
        automatic.clicked.connect(self._automatic)
        self.form.addRow("tesseract.exe", self.program)
        self.form.addRow("", automatic)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.body.addWidget(self.status)
        found = tesseract.find()
        self.status.setText(
            f"In use now: {found}" if found else tesseract.INSTALL_HELP
        )

    def _automatic(self):
        self.program.path = ""
        self.program.name.clear()


def _language_box(languages):
    names = {"eng": "English"}
    box = QComboBox()
    for code in languages:
        box.addItem(names.get(code, code), code)
    box.setCurrentIndex(max(box.findData("eng"), 0))
    return box
