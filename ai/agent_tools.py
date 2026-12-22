"""How the page tools are described to the model, and how its calls are checked.

The model names files by ID only and writes page choices as text like "2-5".
The tool's own Pydantic model has the last word on every call.
"""
from core.page_ranges import parse_pages, parse_ranges
from tools.base import ToolError, check_arguments, read_pdf
from tools.registry import TOOLS

FILE_ID = {"type": "string", "description": "a file ID such as file1"}
PAGES = {"type": "string", "description": 'pages such as "2-5", "1,3" or "all"'}

# What the model is shown for each tool: {tool: {argument: its schema}}
PARAMETERS = {
    "merge": {
        "file_ids": {
            "type": "array",
            "items": FILE_ID,
            "description": "the files in the order they are joined",
        },
    },
    "split": {
        "file_id": FILE_ID,
        "ranges": {
            "type": "string",
            "description": 'one new file for each part, such as "1-3,4-6"',
        },
        "every": {
            "type": "integer",
            "description": "or a new file every this many pages",
        },
    },
    "extract": {"file_id": FILE_ID, "pages": PAGES},
    "delete": {"file_id": FILE_ID, "pages": PAGES},
    "reorder": {
        "file_id": FILE_ID,
        "order": {
            "type": "string",
            "description": 'every page once in the new order, such as "3,1-2", '
            'or "reverse"',
        },
    },
    "rotate": {
        "file_id": FILE_ID,
        "pages": PAGES,
        "angle": {
            "type": "integer",
            "description": "degrees clockwise: 90, 180 or 270",
        },
    },
    "remove_blank": {"file_id": FILE_ID},  # the app finds and confirms the pages
}
OPTIONAL = {"split": {"ranges", "every"}}

# Not tools on files: ways for the model to say something else is needed
ASK_USER = "ask_user"
CANNOT = "cannot_do"
QUESTION = "answer_question"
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
        "Only for a question or small talk, never for an order to change files.",
        {},
    ),
}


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


def definitions():
    """The tools in the form Ollama wants."""
    tools = [
        _function(name, TOOLS[name].description, properties, OPTIONAL.get(name, ()))
        for name, properties in PARAMETERS.items()
    ]
    return tools + [_function(name, *about) for name, about in OTHERS.items()]


def prepare(name, arguments, store, allowed):
    """Check a proposed call and return the arguments for the real tool.

    "allowed" holds the file IDs the model was told about. Raises ToolError.
    """
    if name not in PARAMETERS:
        raise ToolError(f"There is no tool called {name}.")
    if not isinstance(arguments, dict):
        raise ToolError("The arguments could not be read.")
    known = PARAMETERS[name]
    # Models often send "" or null for an argument they did not mean to use
    arguments = {k: v for k, v in arguments.items() if v not in (None, "")}
    if unknown := [key for key in arguments if key not in known]:
        raise ToolError(f"{name} has no argument called {', '.join(unknown)}.")
    needed = set(known) - OPTIONAL.get(name, set())
    if missing := sorted(needed - set(arguments)):
        raise ToolError(f"{name} needs: {', '.join(missing)}.")

    counts = {}
    ids = arguments.get("file_ids", arguments.get("file_id"))
    for file_id in ids if isinstance(ids, list) else [ids]:
        if file_id not in allowed:
            raise ToolError(f"Unknown file: {file_id}. Use a file ID from the list.")
        counts[file_id] = len(read_pdf(store, file_id).pages)

    ready = dict(arguments)
    if name == "remove_blank":  # its pages are only known after looking
        return ready
    if name in ("delete", "rotate"):
        count = counts[ready["file_id"]]
        ready["pages"] = _pages(parse_pages, ready["pages"], count)
        if name == "delete" and len(ready["pages"]) == count:
            raise ToolError("You cannot remove every page.")
    elif name == "reorder":
        ready["order"] = _order(ready["order"], counts[ready["file_id"]])
    elif name == "extract":
        ready["pages"] = _as_text(ready["pages"])
        if ready["pages"].strip().lower() == "all":
            ready["pages"] = f"1-{counts[ready['file_id']]}"
        _pages(parse_ranges, ready["pages"], counts[ready["file_id"]])
    elif name == "split" and "ranges" in ready:
        ready["ranges"] = _as_text(ready["ranges"])

    check_arguments(TOOLS[name], ready)
    return ready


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

    labels = {"file_id": "file", "file_ids": "files"}
    return [
        f"{labels.get(key, key)}: {shown(value)}"
        for key, value in arguments.items()
        if value not in (None, "")
    ]
