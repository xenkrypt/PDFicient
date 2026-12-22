"""The list of all tools."""
from tools import merge

TOOLS = {module.TOOL.name: module.TOOL for module in [merge]}
