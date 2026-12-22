"""Reads page choices typed like "1,3,5-8". Page numbers start at 1."""
import re


def parse_ranges(text, page_count):
    """Return one list of page numbers for each comma-separated part.

    "1,3,5-6" gives [[1], [3], [5, 6]]. Raises ValueError with a message
    for the user.
    """
    groups = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        match = re.fullmatch(r"([0-9]+)(?:\s*-\s*([0-9]+))?", part)
        if not match:
            raise ValueError(f'"{part}" is not a page number or a range like 5-8.')
        first = int(match[1])
        last = int(match[2] or first)
        for number in (first, last):
            if not 1 <= number <= page_count:
                raise ValueError(
                    f"Page {number} does not exist. Pages go from 1 to {page_count}."
                )
        if last < first:
            raise ValueError(f'"{part}" is backwards. Write it as {last}-{first}.')
        groups.append(list(range(first, last + 1)))
    if not groups:
        raise ValueError("Enter at least one page number.")
    return groups


def parse_pages(text, page_count):
    """Return page numbers in order, without repeats, for "all" or "1,3,5-8"."""
    if text.strip().lower() == "all":
        return list(range(1, page_count + 1))
    groups = parse_ranges(text, page_count)
    return sorted({number for group in groups for number in group})
