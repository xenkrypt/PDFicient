"""The column of small page images beside the preview.

Click to select pages (Ctrl or Shift for more), drag to put them in a new order.
Each item remembers its page number, so dragging never changes the file.
"""
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtPdf import QPdfPageRenderer
from PySide6.QtWidgets import QAbstractItemView, QListView, QListWidget, QListWidgetItem

IMAGE_BOX = QSize(100, 130)


class Thumbnails(QListWidget):
    page_clicked = Signal(int)  # page number, starting at 1
    order_changed = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("thumbnails")
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.TopToBottom)
        self.setWrapping(False)
        self.setMovement(QListView.Movement.Static)
        # These come after setMovement, which would switch dragging off
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDropIndicatorShown(True)
        self.setIconSize(IMAGE_BOX)
        self.setGridSize(QSize(124, 164))
        self.setFixedWidth(160)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.itemClicked.connect(lambda item: self.page_clicked.emit(_number(item)))
        self.verticalScrollBar().valueChanged.connect(self._draw_visible)

        self.renderer = None
        self.pages = []  # the item for each page, in the file's order
        self.sizes = []  # image size for each page
        self.current = None  # the item for the page the preview shows
        self.requested = set()
        self.rendered = set()

    def set_document(self, document):
        """Show the pages of an open document, or nothing when it is None."""
        if self.renderer is not None:
            self.renderer.pageRendered.disconnect(self._page_drawn)
            self.renderer.deleteLater()
            self.renderer = None
        self.pages = []
        self.current = None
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
            item.setData(Qt.ItemDataRole.UserRole, page + 1)
            self.addItem(item)
            self.pages.append(item)
        QTimer.singleShot(0, self._draw_visible)

    def show_page(self, number):
        """Mark a page (starting at 1) in bold and scroll to it.

        The selection is left alone, so scrolling never changes which pages
        Delete and Rotate will work on.
        """
        if not 1 <= number <= len(self.pages):
            return
        item = self.pages[number - 1]
        if item is not self.current:
            self._set_bold(self.current, False)
            self._set_bold(item, True)
            self.current = item
        self.scrollToItem(item)
        self._draw_visible()

    def selected_pages(self):
        return sorted(_number(item) for item in self.selectedItems())

    def order(self):
        """Page numbers from top to bottom, as they are arranged now."""
        return [_number(self.item(row)) for row in range(self.count())]

    def is_reordered(self):
        return self.order() != list(range(1, self.count() + 1))

    def reset_order(self):
        for row, item in enumerate(self.pages):
            self.insertItem(row, self.takeItem(self.row(item)))
        self.clearSelection()
        self._after_move()

    def move_pages(self, rows, target):
        """Move the items in these rows to sit before row "target"."""
        rows = sorted(rows)
        target -= sum(1 for row in rows if row < target)
        moved = [self.takeItem(row) for row in reversed(rows)][::-1]
        for offset, item in enumerate(moved):
            self.insertItem(target + offset, item)
        for item in moved:
            item.setSelected(True)
        self._after_move()

    def drop_row(self, position):
        """The row that pages dropped at this point go in front of."""
        for row in range(self.count()):
            if position.y() < self.visualItemRect(self.item(row)).center().y():
                return row
        return self.count()

    def dragEnterEvent(self, event):
        super().dragEnterEvent(event)
        if event.source() is self:
            event.accept()

    def dragMoveEvent(self, event):
        super().dragMoveEvent(event)  # scrolls when near the top or bottom
        if event.source() is self:
            event.accept()

    def dropEvent(self, event):
        if event.source() is not self:
            event.ignore()
            return
        rows = [self.row(item) for item in self.selectedItems()]
        self.move_pages(rows, self.drop_row(event.position().toPoint()))
        # The items are already moved. Saying "move" would make Qt delete them.
        event.setDropAction(Qt.DropAction.IgnoreAction)
        event.accept()
        self.stopAutoScroll()
        self.setState(QAbstractItemView.State.NoState)

    def _after_move(self):
        self.doItemsLayout()
        self._draw_visible()
        self.order_changed.emit()

    def _set_bold(self, item, bold):
        if item is not None:
            font = item.font()
            font.setBold(bold)
            item.setFont(font)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._draw_visible()

    def _draw_visible(self):
        # Only the pages on screen are drawn, to save time and memory
        if self.renderer is None:
            return
        area = self.viewport().rect()
        for page, item in enumerate(self.pages):
            if page in self.requested:
                continue
            if area.intersects(self.visualItemRect(item)):
                self.requested.add(page)
                self.renderer.requestPage(page, self.sizes[page] * self.devicePixelRatio())

    def _page_drawn(self, page, size, image):
        if page >= len(self.pages) or image.isNull():
            return
        # PDF pages have no background of their own, so paint them on white
        pixmap = QPixmap(image.size())
        pixmap.fill(QColor("white"))
        painter = QPainter(pixmap)
        painter.drawImage(0, 0, image)
        painter.end()
        self._draw_border(pixmap)
        pixmap.setDevicePixelRatio(self.devicePixelRatio())
        self.pages[page].setIcon(self._icon(pixmap))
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


def _number(item):
    return item.data(Qt.ItemDataRole.UserRole)
