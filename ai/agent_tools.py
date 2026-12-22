"""How the tools are described to the model, and how its calls are checked.

The model names files by ID only and writes page choices as text like "2-5".
It never gives a path: folders are filled in here, and the user picks pictures
and text files. Each tool's Pydantic model has the last word on a call.
"""
import re
from typing import get_args

from pydantic import BaseModel, Field, field_validator

from core.page_ranges import parse_pages, parse_ranges
from tools.base import Position, ToolError, check_arguments, chosen_pages, read_pdf
from tools.metadata import FIELDS, read_metadata
from tools.registry import TOOLS

# The groups the model chooses between, before it is shown any tool
GROUPS = {
    "Pages": "merge, split, extract, delete, reorder, rotate, remove blank pages",
    "Edit": "watermark, page numbers, add text or a picture, title and author, "
    "compress (make smaller)",
    "Read": "summarize, answer a question about files, compare two files",
    "Convert": "PDF to pictures, pictures to PDF, text to PDF, save or extract "
    "the text of a PDF",
    "Scans": "find scanned pages, OCR, make a scan searchable",
    "Excel": "put the details of invoices or receipts into a spreadsheet, or "
    "read an Excel sheet",
}
# Words that bring in a group even if the model does not choose it
KEYWORDS = {
    "Pages": r"merge|join|combin|split|extract|delet|remov|blank|reorder|revers|"
    r"rotat|turn|move",
    "Edit": r"watermark|number|stamp|logo|add\b|title|author|subject|metadata|"
    r"compress|smaller|shrink",
    "Read": r"summar|compar|differen",
    "Convert": r"convert|png|jpe?g|pictures?|images?|photos?|txt|text file|to pdf|"
    r"to text|text of|extract\w*( the| all( the)?)? text",
    "Scans": r"ocr|scan|searchable",
    "Excel": r"excel|spreadsheet|workbook|xlsx|sheet|expense",
}

# Ways for the model to say something other than a tool is needed
ASK_USER = "ask_user"
CANNOT = "cannot_do"
QUESTION = "answer_question"
USE_GROUPS = "use_groups"
OTHERS = {
    ASK_USER: (
        "Ask the user when something needed is missing or unclear.",
        {"question": {"type": "string"}},
    ),
    CANNOT: (
        "Say that no tool here can do what was asked.",
        {"reason": {"type": "string"}},
    ),
    QUESTION: (
        "Only for a question or small talk, never for an order to do something.",
        {},
    ),
}


class SummarizeInput(BaseModel):
    file_id: str
    pages: str = "all"


class AskInput(BaseModel):
    file_ids: list[str] = Field(min_length=1)
    question: str

    @field_validator("question")
    @classmethod
    def not_empty(cls, value):
        if not value.strip():
            raise ValueError("Type a question.")
        return value


class ReadSheetInput(BaseModel):
    pass  # the user picks the workbook and sheet


class AddRowsInput(BaseModel):
    file_ids: list[str] = Field(min_length=1)
    fields: list[str] = []


FILE_ID = {"type": "string", "description": "a file ID such as file1"}
FILE_IDS = {"type": "array", "items": FILE_ID}
PAGES = {"type": "string", "description": 'pages such as "2-5", "1,3" or "all"'}
TEXT = {"type": "string"}
NUMBER = {"type": "number"}


def _one_of(*values):
    return {"type": "string", "enum": list(values)}


def _about(text, schema=TEXT):
    return {**schema, "description": text}


PLACE = _one_of(*get_args(Position))

# What the model is shown: {tool: (group, arguments, optional ones)}
SPECS = {
    "merge": ("Pages", {
        "file_ids": {**FILE_IDS, "description": "in the order they are joined"},
    }, ()),
    "split": ("Pages", {
        "file_id": FILE_ID,
        "ranges": _about('one new file for each part, such as "1-3,4-6"'),
        "every": _about("or a new file every this many pages", {"type": "integer"}),
    }, ("ranges", "every")),
    "extract": ("Pages", {"file_id": FILE_ID, "pages": PAGES}, ()),
    "delete": ("Pages", {"file_id": FILE_ID, "pages": PAGES}, ()),
    "reorder": ("Pages", {
        "file_id": FILE_ID,
        "order": _about('every page once in the new order, such as "3,1-2", '
                        'or "reverse"'),
    }, ()),
    "rotate": ("Pages", {
        "file_id": FILE_ID,
        "pages": PAGES,
        "angle": _about("degrees clockwise: 90, 180 or 270", {"type": "integer"}),
    }, ()),
    "remove_blank": ("Pages", {"file_id": FILE_ID}, ()),
    "watermark": ("Edit", {
        "file_id": FILE_ID,
        "text": _about("the words of the watermark"),
        "picture": _about("true to use a picture instead", {"type": "boolean"}),
        "position": PLACE,
        "opacity": _about("1 to 100 percent", NUMBER),
        "pages": PAGES,
    }, ("text", "picture", "position", "opacity", "pages")),
    "page_numbers": ("Edit", {
        "file_id": FILE_ID,
        "position": PLACE,
        "start": _about("the first number", {"type": "integer"}),
        "style": _about('"number" for 1, "page_of" for Page 1 of 9',
                        _one_of("number", "page_of")),
        "pages": PAGES,
    }, ("position", "start", "style", "pages")),
    "add_text": ("Edit", {
        "file_id": FILE_ID,
        "text": TEXT,
        "position": PLACE,
        "font_size": NUMBER,
        "pages": PAGES,
    }, ("position", "font_size", "pages")),
    "add_image": ("Edit", {
        "file_id": FILE_ID,
        "position": PLACE,
        "width": _about("percent of the page width", NUMBER),
        "pages": PAGES,
    }, ("position", "width", "pages")),
    "metadata": ("Edit", {
        "file_id": FILE_ID, "title": TEXT, "author": TEXT, "subject": TEXT,
    }, ("title", "author", "subject")),
    "compress": ("Edit", {
        "file_id": FILE_ID,
        "level": _about("high makes the smallest file",
                        _one_of("low", "medium", "high")),
    }, ("level",)),
    "summarize": ("Read", {"file_id": FILE_ID, "pages": PAGES}, ("pages",)),
    "ask_documents": ("Read", {"file_ids": FILE_IDS, "question": TEXT}, ()),
    "compare": ("Read", {
        "file_id": _about("the older file, a file ID"),
        "other_id": _about("the newer file, a file ID"),
    }, ()),
    "pdf_to_images": ("Convert", {
        "file_id": FILE_ID,
        "format": _one_of("png", "jpeg"),
        "dpi": {"type": "integer"},
        "pages": PAGES,
    }, ("format", "dpi", "pages")),
    "images_to_pdf": ("Convert", {
        "page_size": _one_of("a4", "letter", "image"),
    }, ("page_size",)),
    "text_to_pdf": ("Convert", {
        "text": _about("text the user typed in the request"),
        "file_id": _about("or the ID of a text file"),
        "page_size": _one_of("a4", "letter"),
    }, ("text", "file_id", "page_size")),
    "extract_text": ("Convert", {"file_id": FILE_ID, "pages": PAGES}, ("pages",)),
    "detect_scans": ("Scans", {"file_id": FILE_ID}, ()),
    "run_ocr": ("Scans", {"file_id": FILE_ID, "pages": PAGES}, ("pages",)),
    "searchable_pdf": ("Scans", {"file_id": FILE_ID, "pages": PAGES}, ("pages",)),
    "read_sheet": ("Excel", {}, ()),
    "add_to_excel": ("Excel", {
        "file_ids": {**FILE_IDS, "description": "the invoices to read"},
        "fields": _about("only fields the user named",
                         {"type": "array", "items": TEXT}),
    }, ("fields",)),
}

# Read by the model, not run from the menus
MODELS = {
    "summarize": SummarizeInput, "ask_documents": AskInput,
    "read_sheet": ReadSheetInput, "add_to_excel": AddRowsInput,
}
DESCRIPTIONS = {
    "extract": "Copy pages into a new PDF. To get the words, use extract_text.",
    "summarize": "Summarize a PDF. The summary is shown to the user.",
    "ask_documents": "Answer a question from PDFs. The answer is shown to the user.",
    "images_to_pdf": "Make a PDF from pictures. The app asks the user to pick them.",
    "add_image": "Put a picture on pages. The app asks the user to pick it.",
    "read_sheet": "Show the user an Excel sheet. The app asks which one.",
    "add_to_excel": "Read invoices and write one row for each into Excel. The app "
    "asks for the workbook and lets the user check the rows first.",
}

SAVES_FILES = ("pdf_to_images", "extract_text", "run_ocr")  # need a folder
TYPED = ("text", "title", "author", "subject")  # must be the user's own words


class NeedsAnswer(Exception):
    """The user has to say something before this can be done."""


def _function(name, description, properties, optional=()):
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": [key for key in properties if key not in optional],
            },
        },
    }


def keyword_groups(text):
    return {
        group for group, words in KEYWORDS.items()
        if re.search(rf"\b({words})", text, re.IGNORECASE)
    }


def offered(groups):
    """The names of the tools in these groups."""
    return [name for name, spec in SPECS.items() if spec[0] in groups]


def definitions(groups):
    """The tools of these groups, in the form Ollama wants."""
    tools = []
    for name in offered(groups):
        _, properties, optional = SPECS[name]
        description = DESCRIPTIONS.get(name) or TOOLS[name].description
        tools.append(_function(name, description, properties, optional))
    return tools + [_function(name, *about) for name, about in OTHERS.items()]


def pick_definitions():
    """What the model is offered first: the groups, not the tools."""
    listed = "; ".join(f"{group}: {about}" for group, about in GROUPS.items())
    groups = {"type": "array", "items": _one_of(*GROUPS)}
    pick = _function(
        USE_GROUPS,
        f"Choose every group of PDF tools the request needs. {listed}.",
        {"groups": groups},
    )
    return [pick] + [_function(name, *about) for name, about in OTHERS.items()]


def prepare(name, arguments, store, allowed, groups, words):
    """Check a proposed call. Return (arguments for the tool, what to pick).

    "allowed" maps the file IDs the model was told about to "pdf" or "text".
    "words" is what the user typed. Raises ToolError, or NeedsAnswer.
    """
    if name not in offered(groups):
        raise ToolError(f"There is no tool called {name}.")
    if not isinstance(arguments, dict):
        raise ToolError("The arguments could not be read.")
    _, known, optional = SPECS[name]
    # Models often send "" or null for an argument they did not mean to use
    ready = {k: v for k, v in arguments.items() if v not in (None, "")}
    if unknown := [key for key in ready if key not in known]:
        raise ToolError(f"{name} has no argument called {', '.join(unknown)}.")
    if missing := sorted(set(known) - set(optional) - set(ready)):
        raise ToolError(f"{name} needs: {', '.join(missing)}.")

    counts = _check_files(name, ready, store, allowed)
    for key in TYPED:
        if key in ready and not typed(ready[key], words):
            raise NeedsAnswer(f"What should the {key} say? Type it exactly.")

    pick = _fill_in(name, ready, store, counts)
    if name != "remove_blank":  # its pages are only known after looking
        model = MODELS.get(name) or TOOLS[name].input_model
        # What the user has still to pick is stood in for, so the rest is checked
        stand_in = {"image": {"image_id": "-"}, "images": {"image_ids": ["-"]},
                    "text": {"file_id": "-"}}.get(pick, {})
        check_arguments(_Checked(model), {**ready, **stand_in})
    return ready, pick


class _Checked:
    """check_arguments wants something with an input_model, as a Tool has."""

    def __init__(self, model):
        self.input_model = model


def _check_files(name, ready, store, allowed):
    """Return the page count of each PDF named. Raises ToolError."""
    ids = []
    for key in ("file_id", "other_id", "file_ids"):
        if key in ready:
            value = ready[key]
            ids += value if isinstance(value, list) else [value]
    wanted = "text" if name == "text_to_pdf" else "pdf"
    counts = {}
    for file_id in ids:
        if not isinstance(file_id, str) or file_id not in allowed:
            raise ToolError(f"Unknown file: {file_id}. Use a file ID from the list.")
        if allowed[file_id] != wanted:
            raise ToolError(f"{file_id} is not a {wanted} file.")
        if wanted == "pdf":
            counts[file_id] = len(read_pdf(store, file_id).pages)
    return counts


def typed(value, words):
    """True if the user wrote this, however it was capitalised and spaced."""
    def plain(text):
        return " ".join(str(text).lower().split())

    return plain(value).strip(" .!\"'") in plain(words)


def _fill_in(name, ready, store, counts):
    """Turn what the model wrote into what the tool takes. Return what to pick."""
    count = counts.get(ready.get("file_id"))
    if name in ("delete", "rotate"):
        ready["pages"] = _pages(parse_pages, ready["pages"], count)
        if name == "delete" and len(ready["pages"]) == count:
            raise ToolError("You cannot remove every page.")
    elif name == "reorder":
        ready["order"] = _order(ready["order"], count)
    elif name == "extract":
        ready["pages"] = _as_text(ready["pages"])
        if ready["pages"].strip().lower() == "all":
            ready["pages"] = f"1-{count}"
        _pages(parse_ranges, ready["pages"], count)
    elif name == "split":
        if "ranges" in ready:
            ready["ranges"] = _as_text(ready["ranges"])
    elif "pages" in ready:
        ready["pages"] = _as_text(ready["pages"])
        chosen_pages(ready["pages"], count)

    if name in SAVES_FILES:
        store.output_folder.mkdir(parents=True, exist_ok=True)
        ready["folder"] = str(store.output_folder)
    if name == "metadata":
        given = {key: ready[key] for key in FIELDS if key in ready}
        if not given:
            raise NeedsAnswer("What title, author or subject should it have?")
        # The tool removes what it is not given, so the rest is kept as it is
        ready.update({**read_metadata(store, ready["file_id"]), **given})
    elif name == "watermark":
        if str(ready.pop("picture", "")).lower() == "true":
            ready.pop("text", None)
            return "image"
        if "text" not in ready:
            raise NeedsAnswer("What should the watermark say?")
    elif name == "add_image":
        return "image"
    elif name == "images_to_pdf":
        return "images"
    elif name == "add_to_excel" and isinstance(ready.get("fields"), str):
        ready["fields"] = ready["fields"].split(",")
    elif name == "text_to_pdf" and not ready.keys() & {"text", "file_id"}:
        return "text"
    return None


def _as_text(pages):
    """Models sometimes send a number or a list instead of text."""
    if isinstance(pages, list):
        return ",".join(str(number) for number in pages)
    return str(pages)


def _pages(parse, text, count):
    try:
        return parse(_as_text(text), count)
    except ValueError as error:
        raise ToolError(str(error))


def _order(order, count):
    if _as_text(order).strip().lower() == "reverse":
        return list(range(count, 0, -1))
    groups = _pages(parse_ranges, order, count)
    numbers = [number for group in groups for number in group]
    if sorted(numbers) != list(range(1, count + 1)):
        raise ToolError(
            f"The new order must include every page from 1 to {count} exactly once."
        )
    return numbers


def describe(arguments, store, allowed):
    """The inputs of a call, as lines for the user."""
    if not isinstance(arguments, dict):
        return [str(arguments)[:200]]

    def shown(value):
        if isinstance(value, list):
            return ", ".join(shown(item) for item in value)
        if isinstance(value, str) and value in allowed:
            return store.path(value).name
        return str(value)[:200]

    labels = {"file_id": "file", "file_ids": "files", "other_id": "newer file"}
    return [
        f"{labels.get(key, key)}: {shown(value)}"
        for key, value in arguments.items()
        if value not in (None, "")
    ]
