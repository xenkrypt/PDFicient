from typing import Literal

from pydantic import BaseModel, Field

from tools.base import Results, Tool, ToolError, check_folder, chosen_pages, read_pdf


class PdfToImagesInput(BaseModel):
    file_id: str
    folder: str  # where the pictures are saved
    format: Literal["png", "jpeg"] = "png"
    dpi: int = Field(150, ge=36, le=600)
    pages: str = "all"


def run(store, data):
    from core.pdf_file import PdfError, open_pdf
    from core.render import page_image

    count = len(read_pdf(store, data.file_id).pages)
    numbers = chosen_pages(data.pages, count)
    folder = check_folder(data.folder)
    path = store.path(data.file_id)
    ending = "png" if data.format == "png" else "jpg"

    try:
        document = open_pdf(path)
    except PdfError as error:
        raise ToolError(f"{path.name}: {error}")
    results = []
    try:
        for number in numbers:
            try:
                picture = page_image(
                    document, number - 1, data.dpi, data.format.upper()
                )
            except ValueError as error:
                raise ToolError(str(error))
            # Leading zeros keep the files in page order in a folder
            name = f"{path.stem} page {number:0{len(str(count))}}.{ending}"
            results.append(store.save_bytes(picture, name, folder))
    finally:
        document.close()
    return Results(results)


TOOL = Tool(
    name="pdf_to_images",
    description="Save chosen pages of a PDF as PNG or JPEG pictures.",
    group="Convert",
    input_model=PdfToImagesInput,
    run=run,
)
