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
    # Keep scanning when whitespace and BOMs are mixed, not just one run of each.
    i = 0
    while i < len(value) and (value[i].isspace() or value[i] == "\ufeff"):
        i += 1
    if any(c in value[:i] for c in "\t\r\n") or (i < len(value) and value[i] in "=+-@"):
        return "'" + value
    return value


def web_link(value):
    """Only intended web destinations become workbook hyperlinks."""
    if not isinstance(value, str) or any(c.isspace() or ord(c) < 32 or c == "\\" for c in value):
        return False
    try:
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username is not None:
            return False
        port = parsed.port  # raises for malformed or out-of-range explicit ports
        return port is None or port > 0
    except ValueError:
        return False
