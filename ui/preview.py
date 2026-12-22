"""Shows one PDF, with page navigation and zoom."""
from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.pdf_file import PdfError, open_pdf
from ui.thumbnails import Thumbnails

MIN_ZOOM = 0.25
MAX_ZOOM = 4.0
ZOOM_STEP = 1.25


class Preview(QWidget):
    def __init__(self):
        super().__init__()
        self.path = None
        self.document = None
        self.empty_document = QPdfDocument(self)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_bar())

        self.view = QPdfView()
        self.view.setPageMode(QPdfView.PageMode.MultiPage)
        self.view.setDocument(self.empty_document)
        self.view.pageNavigator().currentPageChanged.connect(self._page_changed)

        self.message = QLabel()
        self.message.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.TextFormat.PlainText)

        self.stack = QStackedWidget()
        self.stack.addWidget(self.message)
        self.stack.addWidget(self.view)

        self.thumbnails = Thumbnails()
        self.thumbnails.page_clicked.connect(self._show_page)
        self.thumbnails.order_changed.connect(self._update_order_buttons)

        body = QHBoxLayout()
        body.setSpacing(0)
        body.addLayout(self._build_page_column())
        body.addWidget(self.stack)
        layout.addLayout(body)

        self.clear()

    def _build_bar(self):
        self.bar = QWidget()
        self.bar.setObjectName("previewBar")
        self.bar.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(8, 4, 8, 4)

        self.previous_button = self._button("Previous", lambda: self._step_page(-1))
        self.page_box = QSpinBox()
        self.page_box.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.page_box.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.page_box.setKeyboardTracking(False)  # jump when typing is finished
        self.page_box.setFixedWidth(56)
        self.page_box.valueChanged.connect(self._go_to_page)
        self.page_count = QLabel()
        self.next_button = self._button("Next", lambda: self._step_page(1))

        self.zoom_out_button = self._button("−", lambda: self._zoom(1 / ZOOM_STEP))
        self.zoom_out_button.setShortcut(QKeySequence.StandardKey.ZoomOut)
        self.zoom_out_button.setToolTip("Zoom out")
        self.zoom_label = QLabel()
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_label.setFixedWidth(52)
        self.zoom_in_button = self._button("+", lambda: self._zoom(ZOOM_STEP))
        self.zoom_in_button.setShortcut(QKeySequence.StandardKey.ZoomIn)
        self.zoom_in_button.setToolTip("Zoom in")
        self.fit_button = self._button("Fit width", self._fit_width)
        self.fit_button.setShortcut(QKeySequence("Ctrl+0"))

        row.addWidget(self.previous_button)
        row.addWidget(self.page_box)
        row.addWidget(self.page_count)
        row.addWidget(self.next_button)
        row.addStretch()
        row.addWidget(self.zoom_out_button)
        row.addWidget(self.zoom_label)
        row.addWidget(self.zoom_in_button)
        row.addWidget(self.fit_button)
        return self.bar

    def _build_page_column(self):
        column = QVBoxLayout()
        column.setSpacing(0)
        column.addWidget(self.thumbnails)

        # Shown only after pages have been dragged into a new order
        self.order_bar = QWidget()
        buttons = QVBoxLayout(self.order_bar)
        self.save_order_button = QPushButton("Save new order")
        self.reset_order_button = QPushButton("Reset")
        self.reset_order_button.clicked.connect(self.thumbnails.reset_order)
        buttons.addWidget(self.save_order_button)
        buttons.addWidget(self.reset_order_button)
        self.order_bar.setFixedWidth(self.thumbnails.width())
        self.order_bar.hide()
        column.addWidget(self.order_bar)
        return column

    def _update_order_buttons(self):
        self.order_bar.setVisible(self.thumbnails.is_reordered())

    def _button(self, text, action):
        button = QToolButton()
        button.setText(text)
        button.clicked.connect(action)
        return button

    def show_file(self, path):
        if path == self.path:
            return
        try:
            document = open_pdf(path)
        except PdfError as error:
            self.clear(str(error))
            return
        self._set_document(document)
        self.path = path
        pages = document.pageCount()
        self.page_box.blockSignals(True)
        self.page_box.setRange(1, pages)
        self.page_box.setValue(1)
        self.page_box.blockSignals(False)
        self.page_count.setText(f"of {pages}")
        self.bar.setEnabled(True)
        self.stack.setCurrentWidget(self.view)
        self._fit_width()
        # The view keeps the last file's scroll position, so start at the top
        self.view.horizontalScrollBar().setValue(0)
        self.view.verticalScrollBar().setValue(0)
        self.thumbnails.show()
        self.thumbnails.show_page(1)
        self._update_buttons()

    def clear(self, message="Add a PDF to get started."):
        self.path = None
        self._set_document(None)
        self.page_box.blockSignals(True)
        self.page_box.setRange(0, 0)
        self.page_box.blockSignals(False)
        self.page_count.setText("of 0")
        self.zoom_label.clear()
        self.previous_button.setEnabled(False)
        self.next_button.setEnabled(False)
        self.bar.setEnabled(False)
        self.thumbnails.hide()
        self.message.setText(message)
        self.stack.setCurrentWidget(self.message)

    def _set_document(self, document):
        old = self.document
        self.document = document
        self.thumbnails.set_document(document)
        self.order_bar.hide()
        self.view.setDocument(document or self.empty_document)
        if old is not None:
            old.close()  # lets go of the file on disk

    def _step_page(self, step):
        self.page_box.setValue(self.page_box.value() + step)

    def go_to(self, number):
        """Jump to a page, staying inside the document."""
        if self.document is not None:
            self._show_page(min(max(number, 1), self.document.pageCount()))

    def _show_page(self, number):
        # A thumbnail was clicked
        self.page_box.blockSignals(True)
        self.page_box.setValue(number)
        self.page_box.blockSignals(False)
        self._go_to_page(number)

    def _go_to_page(self, number):
        self.view.pageNavigator().jump(number - 1, QPointF(), 0)
        self.thumbnails.show_page(number)
        self._update_buttons()

    def _page_changed(self, index):
        # Keeps the page number right while the user scrolls
        if self.document is None:
            return
        self.page_box.blockSignals(True)
        self.page_box.setValue(index + 1)
        self.page_box.blockSignals(False)
        self.thumbnails.show_page(index + 1)
        self._update_buttons()

    def _update_buttons(self):
        page = self.page_box.value()
        self.previous_button.setEnabled(page > 1)
        self.next_button.setEnabled(page < self.page_box.maximum())

    def fitted_zoom(self):
        """The zoom factor that "Fit width" is currently using."""
        margins = self.view.documentMargins()
        room = self.view.viewport().width() - margins.left() - margins.right()
        page = self.document.pagePointSize(self.page_box.value() - 1)
        return room / (page.width() * self.view.logicalDpiX() / 72)

    def _zoom(self, step):
        if self.view.zoomMode() == QPdfView.ZoomMode.FitToWidth:
            current = self.fitted_zoom()
        else:
            current = self.view.zoomFactor()
        zoom = min(max(current * step, MIN_ZOOM), MAX_ZOOM)
        self.view.setZoomMode(QPdfView.ZoomMode.Custom)
        self.view.setZoomFactor(zoom)
        self.zoom_label.setText(f"{round(zoom * 100)}%")

    def _fit_width(self):
        self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        self.zoom_label.setText("Fit")
