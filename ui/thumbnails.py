"""The column of small page images beside the preview."""
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtPdf import QPdfPageRenderer
from PySide6.QtWidgets import QAbstractItemView, QListView, QListWidget, QListWidgetItem

IMAGE_BOX = QSize(100, 130)


class Thumbnails(QListWidget):
    page_clicked = Signal(int)  # page number, starting at 1

    def __init__(self):
        super().__init__()
        self.setObjectName("thumbnails")
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.TopToBottom)
        self.setWrapping(False)
        self.setMovement(QListView.Movement.Static)
        self.setIconSize(IMAGE_BOX)
        self.setGridSize(QSize(124, 164))
        self.setFixedWidth(160)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.itemClicked.connect(lambda item: self.page_clicked.emit(self.row(item) + 1))
        self.verticalScrollBar().valueChanged.connect(self._draw_visible)

        self.renderer = None
        self.sizes = []  # image size for each page
        self.requested = set()
        self.rendered = set()

    def set_document(self, document):
        """Show the pages of an open document, or nothing when it is None."""
        if self.renderer is not None:
            self.renderer.pageRendered.disconnect(self._page_drawn)
            self.renderer.deleteLater()
            self.renderer = None
        self.clear()
        self.sizes = []
        self.requested = set()
        self.rendered = set()
        if document is None:
            return

        # Pages are drawn on a background thread so the window stays responsive
        self.renderer = QPdfPageRenderer(self)
        self.renderer.setRenderMode(QPdfPageRenderer.RenderMode.MultiThreaded)
        self.renderer.setDocument(document)
        self.renderer.pageRendered.connect(self._page_drawn)

        for page in range(document.pageCount()):
            points = document.pagePointSize(page).toSize()
            size = points.scaled(IMAGE_BOX, Qt.AspectRatioMode.KeepAspectRatio)
            self.sizes.append(size)
            blank = QPixmap(size)
            blank.fill(QColor("white"))
            self._draw_border(blank)
            item = QListWidgetItem(self._icon(blank), str(page + 1))
            item.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            self.addItem(item)
        QTimer.singleShot(0, self._draw_visible)

    def show_page(self, number):
        """Highlight a page (starting at 1) and scroll to it."""
        item = self.item(number - 1)
        if item is not None:
            self.setCurrentItem(item)
            self.scrollToItem(item)
            self._draw_visible()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._draw_visible()

    def _draw_visible(self):
        # Only the pages on screen are drawn, to save time and memory
        if self.renderer is None:
            return
        area = self.viewport().rect()
        for page in range(self.count()):
            if page in self.requested:
                continue
            if area.intersects(self.visualItemRect(self.item(page))):
                self.requested.add(page)
                self.renderer.requestPage(page, self.sizes[page] * self.devicePixelRatio())

    def _page_drawn(self, page, size, image):
        if page >= self.count() or image.isNull():
            return
        # PDF pages have no background of their own, so paint them on white
        pixmap = QPixmap(image.size())
        pixmap.fill(QColor("white"))
        painter = QPainter(pixmap)
        painter.drawImage(0, 0, image)
        painter.end()
        self._draw_border(pixmap)
        pixmap.setDevicePixelRatio(self.devicePixelRatio())
        self.item(page).setIcon(self._icon(pixmap))
        self.rendered.add(page)

    def _draw_border(self, pixmap):
        # Keeps a white page visible on the light theme
        painter = QPainter(pixmap)
        painter.setPen(QColor("#a8abb0"))
        painter.drawRect(pixmap.rect().adjusted(0, 0, -1, -1))
        painter.end()

    def _icon(self, pixmap):
        icon = QIcon(pixmap)
        icon.addPixmap(pixmap, QIcon.Mode.Selected)  # no blue tint when selected
        return icon
