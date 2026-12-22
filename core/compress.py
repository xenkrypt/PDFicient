"""Makes the pictures inside a PDF smaller. Uses Qt, so no extra library."""
from pypdf.generic import NameObject, NumberObject
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QImage


def shrink_images(writer, quality, longest_side):
    """Re-save pictures as JPEG where that makes them smaller.

    Only ordinary 8-bit colour and grey pictures are touched. Anything else
    (black and white scans, CMYK, palettes) is left exactly as it was.
    """
    # Every object in the file; pictures can be nested inside other objects
    for item in list(writer._objects):
        if item is None or not hasattr(item, "get_data"):
            continue
        if item.get("/Subtype") != "/Image":
            continue
        try:
            _shrink(item, quality, longest_side)
        except Exception:
            continue  # a picture we cannot read is better left alone


def _channels(space):
    space = space.get_object() if hasattr(space, "get_object") else space
    if space == "/DeviceRGB":
        return 3
    if space == "/DeviceGray":
        return 1
    if isinstance(space, list) and space[0] == "/ICCBased":
        count = space[1].get_object().get("/N")
        return count if count in (1, 3) else None
    return None


def _shrink(item, quality, longest_side):
    if item.get("/ImageMask") or "/Decode" in item or item.get("/BitsPerComponent") != 8:
        return
    mask = item.get("/Mask")
    if mask is not None and isinstance(mask.get_object(), list):
        return  # "see-through colour" would break with JPEG
    soft = item.get("/SMask")
    if soft is not None and "/Matte" in soft.get_object():
        return
    channels = _channels(item.get("/ColorSpace"))
    if channels is None:
        return

    width, height = item["/Width"], item["/Height"]
    filters = item.get("/Filter")
    filters = filters.get_object() if filters is not None else []
    if not isinstance(filters, list):
        filters = [filters]
    shade = QImage.Format.Format_Grayscale8
    colour = QImage.Format.Format_RGB888
    wanted = shade if channels == 1 else colour

    if filters == ["/DCTDecode"]:
        image = QImage.fromData(item._data, "JPEG")
        if image.isNull() or (image.width(), image.height()) != (width, height):
            return
        image = image.convertToFormat(wanted)
    elif filters in ([], ["/FlateDecode"]):
        data = item.get_data()
        line = width * channels
        if len(data) < line * height:
            return
        image = QImage(data, width, height, line, wanted).copy()
    else:
        return

    if longest_side and max(width, height) > longest_side:
        image = image.scaled(
            longest_side,
            longest_side,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ).convertToFormat(wanted)

    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not image.save(buffer, "JPEG", quality):
        return
    smaller = bytes(buffer.data())
    if len(smaller) >= len(item._data):
        return

    item._data = smaller
    if hasattr(item, "decoded_self"):
        item.decoded_self = None
    item[NameObject("/Filter")] = NameObject("/DCTDecode")
    item[NameObject("/Width")] = NumberObject(image.width())
    item[NameObject("/Height")] = NumberObject(image.height())
    item.pop("/DecodeParms", None)
