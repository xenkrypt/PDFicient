"""The list of all tools."""
from tools import delete, extract, merge, remove_blank, reorder, rotate, split

MODULES = [merge, split, extract, delete, reorder, rotate, remove_blank]
TOOLS = {module.TOOL.name: module.TOOL for module in MODULES}
