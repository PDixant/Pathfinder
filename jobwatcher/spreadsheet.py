"""Output-only rules for text crossing into a spreadsheet."""
from urllib.parse import urlsplit


def append_values(sheet, values):
    """Keep string values as strings without changing numeric/date cells or trusted sheet formulas."""
    sheet.append(values)
    for cell in sheet[sheet.max_row]:
        if isinstance(cell.value, str):
            cell.data_type = "s"


def csv_text(value):
    """Prevent spreadsheet interpretation without changing the saved source value."""
    if not isinstance(value, str) or not value:
        return value
    trimmed = value.lstrip().lstrip("\ufeff").lstrip()
    if value[0] in "\t\r\n" or (trimmed and trimmed[0] in "=+-@"):
        return "'" + value
    return value


def web_link(value):
    """Only intended web destinations become workbook hyperlinks."""
    if not isinstance(value, str) or any(c.isspace() or ord(c) < 32 or c == "\\" for c in value):
        return False
    try:
        parsed = urlsplit(value)
        return parsed.scheme in {"http", "https"} and bool(parsed.hostname) and parsed.username is None
    except ValueError:
        return False
