"""Lays plain text out on pages with Qt, which picks a font for each script."""
import unicodedata

from PySide6.QtCore import QBuffer, QIODevice, QPointF
from PySide6.QtGui import QFont, QPainter, QTextLayout, QTextOption

from core.overlay import new_pdf


def text_to_pdf(text, page_width, page_height, margin, font_size):
    """Return the PDF as bytes. A form feed character starts a new page."""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pdf = new_pdf(buffer, page_width, page_height)
    font = QFont("Arial")
    font.setPointSizeF(font_size)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    option.setTabStopDistance(font_size * 2.5)
    width = page_width - 2 * margin
    height = page_height - 2 * margin

    painter = QPainter(pdf)
    try:
        y = 0
        for number, section in enumerate(text.split("\f")):
            if number:
                pdf.newPage()
                y = 0
            for paragraph in section.split("\n"):
                layout = QTextLayout(paragraph, font, pdf)
                layout.setTextOption(option)
                layout.beginLayout()
                while (line := layout.createLine()).isValid():
                    line.setLineWidth(width)
                    if y and y + line.height() > height:
                        pdf.newPage()
                        y = 0
                    line.setPosition(QPointF(0, y))
                    line.draw(painter, QPointF(margin, margin))
                    y += line.height()
                layout.endLayout()
    finally:
        painter.end()
    buffer.close()
    return bytes(buffer.data())


def unsupported_characters(text):
    """The characters that no installed font can draw, in order of appearance."""
    font = QFont("Arial")
    missing = []
    for character in dict.fromkeys(text):
        # Spaces, controls and accent-like marks have nothing to show alone
        invisible = unicodedata.category(character) in ("Cc", "Cf", "Mn", "Me")
        if character.isascii() or character.isspace() or invisible:
            continue
        layout = QTextLayout(character, font)
        layout.beginLayout()
        layout.createLine()
        layout.endLayout()
        glyphs = [g for run in layout.glyphRuns() for g in run.glyphIndexes()]
        if 0 in glyphs:  # glyph 0 is the "missing" box
            missing.append(character)
    return missing
