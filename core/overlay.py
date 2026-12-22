"""Draws text and pictures with Qt and lays them on top of PDF pages.

Each layer is made the size of the page as it is seen on screen, so rotated
pages and pages of different sizes come out right. No windows or buttons here.
"""
import io
import math

from pypdf import PdfReader
from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImageReader,
    QPageLayout,
    QPageSize,
    QPainter,
    QPdfWriter,
)

MARGIN = 36  # points (half an inch), less on very small pages


def stamp(writer, numbers, draw, same_on_every_page=True):
    """Draw over the chosen pages (starting at 1) of a PdfWriter.

    draw(painter, width, height, number) paints with the top left corner of the
    visible page at 0,0. Sizes are in points.
    """
    layers = {}  # page size -> layer, so a picture is not stored once per page
    for number in numbers:
        page = writer.pages[number - 1]
        seen = seen_size(page)
        key = (seen, None if same_on_every_page else number)
        if key not in layers:
            layers[key] = make_page(*seen, draw, number)
        lay_over(page, layers[key])


def seen_size(page):
    """Width and height of a page as it is shown, after its rotation."""
    width, height = float(page.cropbox.width), float(page.cropbox.height)
    return (height, width) if page.rotation % 360 in (90, 270) else (width, height)


def lay_over(page, layer):
    """Put a layer made for the page "as seen" on top of the page."""
    left, bottom = float(page.cropbox.left), float(page.cropbox.bottom)
    width, height = float(page.cropbox.width), float(page.cropbox.height)
    # From "as seen" to the page's own coordinates
    matrix = {
        0: (1, 0, 0, 1, left, bottom),
        90: (0, 1, -1, 0, left + width, bottom),
        180: (-1, 0, 0, -1, left + width, bottom + height),
        270: (0, -1, 1, 0, left, bottom + height),
    }[page.rotation % 360]
    page.merge_transformed_page(layer, matrix)
    page.compress_content_streams()


def new_pdf(buffer, width, height):
    """A QPdfWriter with pages of this size in points and no margins."""
    pdf = QPdfWriter(buffer)
    pdf.setResolution(72)  # one painter unit is one point
    size = QPageSize(
        QSizeF(width, height),
        QPageSize.Unit.Point,
        "",
        QPageSize.SizeMatchPolicy.ExactMatch,
    )
    pdf.setPageLayout(
        QPageLayout(size, QPageLayout.Orientation.Portrait, QMarginsF(0, 0, 0, 0))
    )
    return pdf


def make_page(width, height, draw, number=1):
    """A one-page see-through PDF with the drawing on it."""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pdf = new_pdf(buffer, width, height)  # must outlive the painter
    painter = QPainter(pdf)
    try:
        draw(painter, width, height, number)
    finally:
        painter.end()
    buffer.close()
    return PdfReader(io.BytesIO(bytes(buffer.data()))).pages[0]


def place(width, height, page_width, page_height, position):
    """Top left corner for a box of this size at a position like "top left"."""
    margin = min(MARGIN, page_width * 0.05, page_height * 0.05)
    if position.endswith("left"):
        x = margin
    elif position.endswith("right"):
        x = page_width - margin - width
    else:
        x = (page_width - width) / 2
    if position.startswith("top"):
        y = margin
    elif position.startswith("bottom"):
        y = page_height - margin - height
    else:
        y = (page_height - height) / 2
    return x, y


def draw_text(painter, page_width, page_height, text, position, size, colour):
    """Text of one or more lines. Long lines wrap inside the margins."""
    font = QFont("Arial")
    font.setPointSizeF(size)
    painter.setFont(font)
    painter.setPen(QColor(colour))

    if position.endswith("left"):
        align = Qt.AlignmentFlag.AlignLeft
    elif position.endswith("right"):
        align = Qt.AlignmentFlag.AlignRight
    else:
        align = Qt.AlignmentFlag.AlignHCenter
    flags = int(align | Qt.TextFlag.TextWordWrap)

    margin = min(MARGIN, page_width * 0.05, page_height * 0.05)
    room = QRectF(0, 0, page_width - 2 * margin, 100000)
    used = painter.boundingRect(room, flags, text)
    x, y = place(used.width(), used.height(), page_width, page_height, position)
    # A little spare width, so rounding never wraps a line that fitted
    spare = 1.0
    painter.drawText(QRectF(x, y, used.width() + spare, used.height()), flags, text)


def text_size_for_width(text, width):
    """The font size at which this text is "width" points wide."""
    font = QFont("Arial")
    font.setPointSizeF(100)
    advance = QFontMetricsF(font).horizontalAdvance(text)
    return 100 * width / advance if advance else 100


def text_box(painter, text, size):
    """Set the font and return the width and height of one line of text."""
    font = QFont("Arial")
    font.setPointSizeF(size)
    painter.setFont(font)
    metrics = QFontMetricsF(font, painter.device())
    return metrics.horizontalAdvance(text), metrics.height()


def draw_turned(painter, page_width, page_height, width, height, position, angle, paint):
    """Place a box turned anticlockwise by "angle", then call paint(rectangle)."""
    cos = abs(math.cos(math.radians(angle)))
    sin = abs(math.sin(math.radians(angle)))
    outer_width = width * cos + height * sin
    outer_height = width * sin + height * cos
    x, y = place(outer_width, outer_height, page_width, page_height, position)
    painter.translate(x + outer_width / 2, y + outer_height / 2)
    painter.rotate(-angle)
    paint(QRectF(-width / 2, -height / 2, width, height))


def load_image(path):
    """Return a QImage, turned the way the camera meant. None if unreadable."""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    image = reader.read()
    return None if image.isNull() else image
