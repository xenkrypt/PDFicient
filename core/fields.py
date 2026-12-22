"""Checks values read from invoices and fits them to a sheet. No UI or AI here.

A value is only kept if it is really written in the PDF. Its page number comes
from where it was found, never from the model.
"""
import re
from dataclasses import dataclass
from datetime import date

DEFAULT_FIELDS = ["Vendor", "Date", "Invoice number", "Total"]

OK, CHECK, MISSING = "ok", "check", "missing"

# Other names the usual fields and column headers go by
SAME = {
    "vendor": ("vendor", "vendorname", "supplier", "suppliername", "seller",
               "merchant", "payee", "company"),
    "date": ("date", "invoicedate", "billdate"),
    "number": ("invoicenumber", "invoiceno", "invoiceid", "invoice", "invno",
               "billnumber", "billno"),
    "total": ("total", "totalamount", "amount", "grandtotal", "invoicetotal",
              "amountdue"),
}
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun",
          "jul", "aug", "sep", "oct", "nov", "dec")
AMOUNT_WORDS = ("total", "amount", "tax", "vat", "gst", "price", "balance", "paid")
MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
DATE = re.compile(
    r"\b(?:\d{4}[-/.]\d{1,2}[-/.]\d{1,2}"
    r"|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?[ -]{MONTH},?[ -]\d{{2,4}}"
    rf"|{MONTH} \d{{1,2}}(?:st|nd|rd|th)?,? \d{{4}})\b",
    re.IGNORECASE,
)
NUMBER = re.compile(r"\d(?:[\d,.]*\d)?")
NOTHING = ("", "none", "null", "n/a", "na", "unknown", "not found", "-")


@dataclass
class Cell:
    value: str  # "" when missing
    page: int | None = None
    status: str = OK
    note: str = ""


def plain(name):
    """"Invoice No." and "invoice no" are the same header."""
    return re.sub(r"[\W_]+", "", str(name).lower())


def role(name):
    """"vendor", "date", "number", "total" or None."""
    key = plain(name)
    return next((role for role, names in SAME.items() if key in names), None)


def kind(name):
    """How the values of a field are written: "date", "amount" or "text"."""
    key = plain(name)
    if "date" in key:
        return "date"
    if role(name) == "total" or (
        role(name) is None and any(word in key for word in AMOUNT_WORDS)
    ):
        return "amount"
    return "text"


def amount(text):
    """The number in "Rs. 1,18,000.00" or "1.234,50 EUR", or None."""
    found = NUMBER.findall(str(text))
    if len(found) != 1:
        return None
    digits = found[0]
    comma, dot = digits.rfind(","), digits.rfind(".")
    if comma > dot and (dot >= 0 or len(digits) - comma == 3):
        digits = digits.replace(".", "").replace(",", ".")  # decimal comma
    elif digits.count(".") > 1:
        digits = digits.replace(".", "")
    digits = digits.replace(",", "")
    try:
        value = float(digits)
    except ValueError:
        return None
    negative = re.search(r"(^\s*-)|(-\s*\d)|^\s*\(.*\)\s*$", str(text))
    return -value if negative else value


def amount_text(value):
    return f"{value:.2f}" if round(value, 2) == value else str(value)


def dates(text):
    """The days a written date can mean, the likeliest first. Often just one."""
    parts = re.findall(r"\d+|[a-z]+", str(text).lower())
    parts = [p for p in parts if p not in ("st", "nd", "rd", "th")]
    if len(parts) != 3:
        return []
    month = next((i for i, p in enumerate(parts) if p[:3] in MONTHS), None)
    if month is not None:
        numbers = [p for i, p in enumerate(parts) if i != month]
        if not all(p.isdigit() for p in numbers):
            return []
        day, year = numbers
        orders = [(year, MONTHS.index(parts[month][:3]) + 1, day)]
    elif not all(p.isdigit() for p in parts):
        return []
    elif len(parts[0]) == 4:
        orders = [tuple(parts)]
    else:
        first, second, year = parts
        orders = [(year, second, first), (year, first, second)]  # day first

    days = []
    for year, month, day in orders:
        year = int(year) + (2000 if len(str(year)) == 2 else 0)
        try:
            found = date(year, int(month), int(day)).isoformat()
        except ValueError:
            continue
        if found not in days:
            days.append(found)
    return days


def _written(value, text):
    """True if these words are in the text, as words of their own."""
    words = value.split()
    pattern = r"\s+".join(map(re.escape, words))
    return bool(re.search(rf"(?<![^\W_]){pattern}(?![^\W_])", text, re.IGNORECASE))


def check(name, raw, pages, from_scan=False):
    """Turn what the model read into a Cell, checked against the PDF.

    "pages" is [(page number, text)].
    """
    raw = " ".join(str(raw or "").split())
    if raw.lower() in NOTHING:
        return Cell("", status=MISSING, note="Not found in the file.")
    not_there = Cell(
        "", status=MISSING,
        note=f'The model read "{raw[:60]}", which is not written in the file.',
    )
    sort = kind(name)
    notes = []

    if sort == "amount":
        value = amount(raw)
        if value is None:
            return not_there
        places = [
            (number, line)
            for number, text in pages
            for line in text.splitlines()
            if any(amount(n) == abs(value) for n in NUMBER.findall(line))
        ]
        if not places:
            return not_there
        # Prefer the line that names it, such as the one saying "Total"
        named = [p for p in places if re.search(
            r"total|due|amount|balance|" + re.escape(name), p[1], re.IGNORECASE
        )]
        page = (named or places)[-1][0]
        if not named:
            notes.append("Not on a line that says what it is.")
        shown = amount_text(value)
    elif sort == "date":
        wanted = dates(raw)
        places = [
            (number, meanings)
            for number, text in pages
            for meanings in map(dates, DATE.findall(text))
            if set(meanings) & set(wanted)
        ]
        if not places:
            return not_there
        page, meanings = places[0]
        shown = meanings[0]  # as the file writes it, not as the model did
        if len(meanings) > 1:
            notes.append(f"Day and month could be swapped: {meanings[1]}.")
    else:
        page = next((n for n, text in pages if _written(raw, text)), None)
        if page is None:
            return not_there
        shown = raw

    if from_scan:
        notes.append("Read by OCR from a scan.")
    return Cell(shown, page, CHECK if notes else OK, " ".join(notes))


def for_excel(name, text):
    """The value to store for what the table shows: a number, a date or text."""
    text = str(text).strip()
    if not text:
        return None
    sort = kind(name)
    if sort == "amount" and re.fullmatch(r"-?[\d,.]+", text):
        value = amount(text)
        return text if value is None else value
    if sort == "date":
        return (dates(text) or [text])[0]
    return text


# The sheet

def header_row(rows, fields):
    """Which row holds the column headers, or None for an empty sheet."""
    filled = [i for i, row in enumerate(rows[:10]) if any(v not in (None, "") for v in row)]
    if not filled:
        return None
    roles = {role(f) or plain(f) for f in fields}

    def matches(i):
        return sum((role(v) or plain(v)) in roles for v in rows[i] if v not in (None, ""))

    best = max(filled, key=matches)
    if matches(best):
        return best
    # A title above the table fills one cell; headers fill several
    return next(
        (i for i in filled if sum(v not in (None, "") for v in rows[i]) > 1), filled[0]
    )


def match_headers(fields, headers):
    """{field: column index, or None if no header fits}."""
    used, matched = set(), {}
    keys = [plain(h) if h not in (None, "") else "" for h in headers]
    for same in (lambda f, k: k == plain(f),
                 lambda f, k: role(f) is not None and role(k) == role(f)):
        for field in fields:
            if matched.get(field) is not None:
                continue
            matched[field] = next(
                (i for i, k in enumerate(keys) if k and i not in used and same(field, k)),
                None,
            )
            used.add(matched[field])
    return matched


def _comparable(what, value):
    if value in (None, ""):
        return None
    if what == "total":
        value = value if isinstance(value, (int, float)) else amount(value)
        return None if value is None else round(float(value), 2)
    if what == "date":
        return (dates(str(value)[:10]) or [plain(value)])[0]
    key = plain(value)
    return (key.lstrip("0") or "0") if what == "number" else key


def _keys(row):
    """What tells an invoice apart, from {role: value}."""
    values = {what: _comparable(what, v) for what, v in row.items()}
    if values.get("number") is not None:
        return values["number"], values.get("vendor")
    parts = tuple(values.get(what) for what in ("vendor", "date", "total"))
    return None if None in parts else parts


def duplicates(new_rows, sheet_rows):
    """Indexes of the new rows whose invoice is already there.

    Both are lists of {role: value}. A row repeated within the new ones counts.
    """
    def same(a, b):
        if a is None or b is None or len(a) != len(b):
            return False
        if len(a) == 2:  # number and vendor; a missing vendor does not clear it
            return a[0] == b[0] and (None in (a[1], b[1]) or a[1] == b[1])
        return a == b

    seen = [_keys(row) for row in sheet_rows]
    found = []
    for index, row in enumerate(new_rows):
        key = _keys(row)
        if any(same(key, other) for other in seen):
            found.append(index)
        seen.append(key)
    return found
