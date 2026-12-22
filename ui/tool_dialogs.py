"""The small window each tool opens to ask for its settings.

Each dialog has arguments(), which gives the input for the tool.
"""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QSpinBox,
    QVBoxLayout,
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


def _file_label(name, page_count):
    word = "page" if page_count == 1 else "pages"
    label = QLabel(f"{name}: {page_count} {word}")
    label.setTextFormat(Qt.TextFormat.PlainText)
    return label
