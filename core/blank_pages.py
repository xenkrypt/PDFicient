"""Decides whether a page looks blank by drawing it and looking at it.

This works for typed pages and scanned pages alike. No windows or buttons here.
"""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtPdf import QPdfDocumentRenderOptions

LONG_SIDE = 1000  # pixels, enough for small print to show
EDGE = 0.02  # outer part ignored, where scanners leave shadows
PAPER_DARKEST = 180  # 0 is black, 255 is white
INK_STEP = 32  # this much darker than the paper counts as a mark
MARK_LIMIT = 0.00003  # share of marked pixels a blank page may have (dust)


def looks_blank(document, index):
    """True if the page (starting at 0) of an open QPdfDocument looks empty.

    When in doubt the answer is False, so content is not thrown away.
    """
    points = document.pagePointSize(index)
    size = points.scaled(LONG_SIDE, LONG_SIDE, Qt.AspectRatioMode.KeepAspectRatio)
    size = QSize(max(1, round(size.width())), max(1, round(size.height())))

    options = QPdfDocumentRenderOptions()
    options.setRenderFlags(QPdfDocumentRenderOptions.RenderFlag.Annotations)
    drawn = document.render(index, size, options)
    if drawn.isNull():
        return False

    # Pages have no background of their own, so lay them on white
    image = QImage(drawn.size(), QImage.Format.Format_RGB32)
    image.fill(Qt.GlobalColor.white)
    painter = QPainter(image)
    painter.drawImage(0, 0, drawn)
    painter.end()
    image = image.convertToFormat(QImage.Format.Format_Grayscale8)

    data = bytes(image.constBits())
    left, top = int(image.width() * EDGE), int(image.height() * EDGE)
    line = image.bytesPerLine()
    pixels = b"".join(
        data[row * line + left : row * line + image.width() - left]
        for row in range(top, image.height() - top)
    )
    if not pixels:
        return False

    sample = sorted(pixels[::101])
    paper = sample[len(sample) // 2]  # the most typical shade
    if paper < PAPER_DARKEST:
        return False  # a dark page or a photo, not empty paper

    marks = pixels.translate(bytes(value < paper - INK_STEP for value in range(256)))
    return marks.count(1) <= len(pixels) * MARK_LIMIT
