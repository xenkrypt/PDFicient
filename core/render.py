"""Turns PDF pages into pictures and text with QtPdf. No windows or buttons."""
from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtPdf import QPdfDocumentRenderOptions

MAX_PIXELS = 100_000_000  # beyond this a page would use too much memory


def page_image(document, index, dpi, image_format):
    """The page (starting at 0) as PNG or JPEG bytes on a white background."""
    points = document.pagePointSize(index)
    width = max(1, round(points.width() * dpi / 72))
    height = max(1, round(points.height() * dpi / 72))
    if width * height > MAX_PIXELS:
        raise ValueError(f"Page {index + 1} is too large at {dpi} DPI. Use a lower DPI.")

    options = QPdfDocumentRenderOptions()
    options.setRenderFlags(QPdfDocumentRenderOptions.RenderFlag.Annotations)
    drawn = document.render(index, QSize(width, height), options)
    if drawn.isNull():
        raise ValueError(f"Page {index + 1} could not be drawn.")

    image = QImage(drawn.size(), QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    painter.drawImage(0, 0, drawn)
    painter.end()
    image.setDotsPerMeterX(round(dpi / 0.0254))
    image.setDotsPerMeterY(round(dpi / 0.0254))

    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, image_format, 90 if image_format == "JPEG" else -1):
        raise ValueError(f"Page {index + 1} could not be saved as a picture.")
    return bytes(buffer.data())


def page_text(document, index):
    text = document.getAllText(index).text()
    return text.replace("\r\n", "\n").replace("\r", "\n")
