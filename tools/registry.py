"""The list of all tools."""
from tools import (
    add_image,
    add_text,
    compare,
    compress,
    delete,
    detect_scans,
    extract,
    extract_text,
    images_to_pdf,
    merge,
    metadata,
    page_numbers,
    pdf_to_images,
    remove_blank,
    reorder,
    rotate,
    run_ocr,
    searchable_pdf,
    split,
    text_to_pdf,
    watermark,
)

MODULES = [
    merge, split, extract, delete, reorder, rotate, remove_blank,
    watermark, page_numbers, add_text, add_image, metadata, compress,
    pdf_to_images, images_to_pdf, text_to_pdf, extract_text,
    detect_scans, run_ocr, searchable_pdf, compare,
]
TOOLS = {module.TOOL.name: module.TOOL for module in MODULES}
