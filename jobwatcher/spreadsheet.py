"""Output-only rules for text crossing into a spreadsheet."""
from .weblinks import is_web_url


def append_values(sheet, values):
    """Keep string values as strings without changing numeric/date cells or trusted sheet formulas."""
    from openpyxl.cell import Cell

    # Worksheet.append assigns coordinates to supplied cells. Reading max_row or
    # indexing a whole row here rescans all prior cells for each new posting.
    cells = [Cell(sheet, value=value) for value in values]
    for cell in cells:
        if isinstance(cell.value, str):
            cell.data_type = "s"
    sheet.append(cells)
    return cells[0].row if cells else None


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
    return is_web_url(value)
