"""The list of all tools."""
from tools import extract, merge, split

TOOLS = {module.TOOL.name: module.TOOL for module in [merge, split, extract]}
