"""The screens for putting invoice details into Excel, and the steps between them.

Nothing is written until the user has seen the values, chosen the workbook and
said yes.
"""
from contextlib import contextmanager
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
)

from core import excel
from core import fields as checks
from ui.tool_dialogs import ToolDialog

TITLE = "Invoices to Excel"
EXCEL_FILTER = "Excel workbooks (*.xlsx *.xlsm)"
NEW_COLUMN = "new"
# Half see-through, so the text stays readable in the dark and light themes
TINTS = {checks.CHECK: QColor(214, 160, 40, 90), checks.MISSING: QColor(200, 60, 60, 90)}
ROWS_SHOWN = 30


@contextmanager
def _waiting():
    QGuiApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        yield
    finally:
        QGuiApplication.restoreOverrideCursor()


class FieldsDialog(ToolDialog):
    def __init__(self, parent, names):
        super().__init__(parent, TITLE, "Read the files")
        label = QLabel("Fields to read, separated by commas")
        self.names = QLineEdit(", ".join(names))
        self.body.addWidget(label)
        self.body.addWidget(self.names)

    def fields(self):
        found = {}
        for name in self.names.text().split(","):
            name = " ".join(name.split())
            if name:
                found.setdefault(checks.plain(name) or name, name)
        return list(found.values())


class ReviewDialog(ToolDialog):
    """The values that were read, which the user can correct."""

    def __init__(self, parent, names, invoices):
        super().__init__(parent, TITLE, "Choose workbook")
        self.names = names
        self.invoices = invoices
        self.resize(900, 420)
        hint = QLabel(
            "Red: not found, so left empty. Yellow: please check. Point at a cell "
            "to see why. Double-click to correct it. Untick a row to leave it out."
        )
        hint.setWordWrap(True)
        self.body.addWidget(hint)

        headers = [*names, "Source file", "Page"]
        table = self.table = QTableWidget(len(invoices), len(headers))
        table.setHorizontalHeaderLabels(headers)
        table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        for row, invoice in enumerate(invoices):
            for column, name in enumerate(names):
                cell = invoice.cells[name]
                item = QTableWidgetItem(cell.value)
                item.setData(Qt.ItemDataRole.UserRole, cell.value)
                item.setToolTip(cell.note)
                if cell.status in TINTS:
                    item.setBackground(TINTS[cell.status])
                if column == 0:  # its box says whether the row is added
                    item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                    item.setCheckState(Qt.CheckState.Checked)
                table.setItem(row, column, item)
            pages = sorted({c.page for c in invoice.cells.values() if c.page})
            for column, text in (
                (len(names), invoice.name),
                (len(names) + 1, ", ".join(map(str, pages))),
            ):
                item = QTableWidgetItem(text)
                item.setFlags(Qt.ItemFlag.ItemIsEnabled)
                item.setToolTip(invoice.path)
                table.setItem(row, column, item)
        table.itemChanged.connect(self._edited)
        self.body.addWidget(table)
        self._widen()

    def _widen(self):
        """Make every value readable. Qt's own sizing cuts the text short."""
        self.table.ensurePolished()
        measure = self.table.fontMetrics().horizontalAdvance
        for column in range(self.table.columnCount()):
            texts = [self.table.horizontalHeaderItem(column).text()] + [
                self.table.item(row, column).text()
                for row in range(self.table.rowCount())
            ]
            room = 70 if column == 0 else 40  # the first one has a tick box too
            self.table.setColumnWidth(column, min(max(map(measure, texts)) + room, 320))

    def _edited(self, item):
        # A value the user has typed is no longer in doubt
        if item.column() < len(self.names):
            if item.text() != item.data(Qt.ItemDataRole.UserRole):
                item.setData(Qt.ItemDataRole.UserRole, item.text())
                item.setBackground(QBrush())
                item.setToolTip("Typed by you.")

    def rows(self):
        """[(invoice, {field: text})] for the ticked rows."""
        return [
            (invoice, {
                name: self.table.item(row, column).text().strip()
                for column, name in enumerate(self.names)
            })
            for row, invoice in enumerate(self.invoices)
            if self.table.item(row, 0).checkState() == Qt.CheckState.Checked
        ]


class TargetDialog(ToolDialog):
    """Which workbook and sheet. To read, only ones that exist can be chosen."""

    def __init__(self, parent, writing=True):
        super().__init__(parent, TITLE if writing else "Read a sheet",
                         "Continue" if writing else "Read")
        self.writing = writing
        self.path = ""

        row = QHBoxLayout()
        self.shown = QLineEdit()
        self.shown.setReadOnly(True)
        row.addWidget(self.shown, 1)
        for text, action in (("Existing...", self._open), ("New...", self._new)):
            if writing or text != "New...":
                button = QPushButton(text)
                button.setAutoDefault(False)
                button.clicked.connect(action)
                row.addWidget(button)

        self.sheet = QComboBox()
        self.sheet.setEditable(writing)
        form = QFormLayout()
        form.addRow("Workbook", row)
        form.addRow("Sheet", self.sheet)
        self.body.addLayout(form)
        if writing:
            self.body.addWidget(QLabel("Type a new name to make a new sheet."))

        box = self.findChild(QDialogButtonBox)
        self.go = next(
            b for b in box.buttons()
            if box.buttonRole(b) == QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.sheet.currentTextChanged.connect(self._update)
        self._update()

    def _update(self):
        self.go.setEnabled(bool(self.path and self.sheet.currentText().strip()))

    def _open(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose a workbook", "", EXCEL_FILTER
        )
        if path:
            self.choose(path)

    def _new(self):
        # An existing file is not replaced, only added to, so Qt need not ask
        path, _ = QFileDialog.getSaveFileName(
            self, "New workbook", str(Path.home() / "expenses.xlsx"), EXCEL_FILTER,
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if path:
            if Path(path).suffix.lower() not in excel.SUFFIXES:
                path += ".xlsx"
            self.choose(path)

    def choose(self, path):
        sheets = []
        if Path(path).is_file():
            try:
                with _waiting():
                    sheets = excel.sheet_names(path)
            except excel.ExcelError as error:
                QMessageBox.warning(self, self.windowTitle(), str(error))
                return
        self.path = str(Path(path))
        self.shown.setText(self.path)
        self.sheet.clear()
        self.sheet.addItems(sheets or ["Expenses"])
        self._update()

    def target(self):
        return self.path, self.sheet.currentText().strip()


class MappingDialog(ToolDialog):
    """Asked when the sheet's headers do not match the fields."""

    def __init__(self, parent, names, headers, matched):
        super().__init__(parent, "Match the columns", "Continue")
        label = QLabel("These fields do not all match the sheet's column headers. "
                       "Where should each one go?")
        label.setWordWrap(True)
        self.body.addWidget(label)
        form = QFormLayout()
        self.boxes = {}
        for name in names:
            box = QComboBox()
            for index, header in enumerate(headers):
                if header not in (None, ""):
                    box.addItem(str(header), index)
            box.addItem("Add a new column", NEW_COLUMN)
            box.addItem("Leave out", None)
            if matched.get(name) is not None:
                box.setCurrentIndex(box.findData(matched[name]))
            else:
                box.setCurrentIndex(box.count() - 1)
            form.addRow(name, box)
            self.boxes[name] = box
        self.body.addLayout(form)

    def mapping(self):
        return {name: box.currentData() for name, box in self.boxes.items()}

    def accept(self):
        used = [c for c in self.mapping().values() if isinstance(c, int)]
        if len(used) != len(set(used)):
            QMessageBox.warning(self, self.windowTitle(),
                                "Two fields go to the same column.")
            return
        super().accept()


# The steps

def read_for_user(parent):
    """Ask for a sheet and return it as text, or None."""
    dialog = TargetDialog(parent, writing=False)
    if not dialog.exec():
        return None
    path, sheet = dialog.target()
    try:
        with _waiting():
            rows = excel.read_sheet(path, sheet).rows
    except excel.ExcelError as error:
        QMessageBox.warning(parent, "Read a sheet", str(error))
        return None
    lines = [
        " | ".join("" if value is None else str(value) for value in row)
        for row in rows[:ROWS_SHOWN]
    ]
    if len(rows) > ROWS_SHOWN:
        lines.append(f"... and {len(rows) - ROWS_SHOWN} more rows")
    return f"{Path(path).name}, sheet {sheet}:\n" + ("\n".join(lines) or "(empty)")


def review_and_save(parent, names, invoices):
    """Show the values, then write what the user confirms.

    Returns what to tell the user, or None if nothing was written.
    """
    review = ReviewDialog(parent, names, invoices)
    while review.exec():
        rows = review.rows()
        if not rows:
            QMessageBox.information(parent, TITLE, "Tick at least one row.")
            continue
        target = TargetDialog(parent)
        if not target.exec():
            continue  # back to the values, as they were left
        try:
            done = _save(parent, names, rows, *target.target())
        except excel.ExcelError as error:
            QMessageBox.warning(parent, TITLE, str(error))
            continue
        if done:
            return done
    return None


def _columns(parent, names, contents):
    """Return (header row index, {field: column}, {column: new header}), or None."""
    header = checks.header_row(contents.rows, names)
    if header is None:  # an empty sheet gets the field names as its headers
        columns = {name: index for index, name in enumerate(names)}
        return 0, columns, dict(enumerate(names))

    headers = contents.rows[header]
    columns = checks.match_headers(names, headers)
    if None in columns.values():
        dialog = MappingDialog(parent, names, headers, columns)
        if not dialog.exec():
            return None
        columns = dialog.mapping()
    added, width = {}, len(headers)
    for name, column in columns.items():
        if column == NEW_COLUMN:
            columns[name], added[width] = width, name
            width += 1
    return header, columns, added


def _save(parent, names, rows, path, sheet):
    excel.check_not_open(path)
    with _waiting():
        contents = excel.read_sheet(path, sheet)
    found = _columns(parent, names, contents)
    if found is None:
        return None
    header, columns, new_headers = found
    used = {name: column for name, column in columns.items() if column is not None}
    if not used:
        QMessageBox.information(parent, TITLE, "Every field was left out.")
        return None

    values = [
        {name: checks.for_excel(name, text) for name, text in row.items()}
        for _, row in rows
    ]

    # Is any invoice there already?
    where = {}
    if contents.rows:
        where = {
            checks.role(h): i for i, h in enumerate(contents.rows[header])
            if checks.role(h)
        }
    where.update({checks.role(n): c for n, c in used.items() if checks.role(n)})
    there = [
        {what: row[column] for what, column in where.items() if column < len(row)}
        for row in contents.rows[header + 1:]
    ]
    new = [
        {checks.role(n): v for n, v in row.items() if checks.role(n)}
        for row in values
    ]
    repeated = checks.duplicates(new, there)
    if repeated:
        files = "\n".join(rows[i][0].name for i in repeated[:15])
        box = QMessageBox(
            QMessageBox.Icon.Warning, "Already in the sheet?",
            f"These invoices seem to be in the sheet already, or twice here:\n\n{files}",
            parent=parent,
        )
        skip = box.addButton("Leave them out", QMessageBox.ButtonRole.AcceptRole)
        anyway = box.addButton("Add anyway", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(skip)
        box.exec()
        if box.clickedButton() is skip:
            values = [v for i, v in enumerate(values) if i not in repeated]
        elif box.clickedButton() is not anyway:
            return None
    if not values:
        QMessageBox.information(parent, TITLE, "There is nothing new to add.")
        return None

    width = max(used.values()) + 1
    table = []
    for row in values:
        line = [None] * width
        for name, column in used.items():
            line[column] = row[name]
        table.append(line)

    name = Path(path).name
    count = f"{len(table)} row" + ("" if len(table) == 1 else "s")
    notes = [f'Add {count} to sheet "{sheet}" in {name}?']
    if Path(path).is_file():
        notes.append("A backup of the workbook is made first.")
    else:
        notes.append("The workbook is new.")
    if new_headers and contents.rows:
        notes.append(f"New columns: {', '.join(new_headers.values())}.")
    left_out = [n for n in names if n not in used]
    if left_out:
        notes.append(f"Not written: {', '.join(left_out)}.")
    if contents.rows and not (
        "number" in where or {"vendor", "date", "total"} <= where.keys()
    ):
        notes.append("The sheet has no invoice number column, so invoices already "
                     "in it cannot be spotted.")
    empty = sum(line[column] is None for line in table for column in used.values())
    if empty:
        notes.append(f"Values left empty: {empty}.")
    if contents.tables:
        notes.append(f"The sheet has an Excel table ({', '.join(contents.tables)}). "
                     "The new rows will not become part of it.")
    if contents.has_totals:
        notes.append("The sheet seems to have a totals row at the bottom. The new "
                     "rows will go below it.")
    answer = QMessageBox.question(
        parent, TITLE, "\n\n".join(notes),
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    if answer != QMessageBox.StandardButton.Yes:
        return None

    with _waiting():
        saved = excel.add_rows(path, sheet, table, new_headers, header)
    done = f'Added {count} to sheet "{sheet}" in {name}.'
    return done + (f"\nBackup: {saved.name}" if saved else "")
