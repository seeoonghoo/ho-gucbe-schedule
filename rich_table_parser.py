BORDER_CHARS = "┃│"


def _split_row(line: str) -> list[str]:
    stripped = line.strip().strip(BORDER_CHARS)
    delimiter = "┃" if "┃" in line else "│"
    return [cell.strip() for cell in stripped.split(delimiter)]


def parse_rich_table(output: str) -> list[dict]:
    """Parse a Rich-style box-drawing table into a list of row dicts.

    Args:
        output: The raw CLI output string containing a table rendered with
            Rich's Unicode box-drawing characters (e.g. ┏━┳━┓ / ┃ ┃ / │ │).
            The first bordered content row is treated as the header; each
            subsequent bordered content row becomes one result dict, keyed
            by the header cell text. Border/separator lines (┏━┓, ┡━┩, └─┘,
            etc.) are ignored automatically.

    Returns:
        A list of dicts, one per data row, mapping header names to the
        corresponding cell values (both stripped of surrounding whitespace).
        Returns an empty list if `output` is empty or contains only
        whitespace (i.e. no bordered content lines are found).
    """
    content_lines = [
        line for line in output.splitlines()
        if line.strip() and line.strip()[0] in BORDER_CHARS
    ]
    if not content_lines:
        return []

    header = _split_row(content_lines[0])
    rows = []
    for line in content_lines[1:]:
        values = _split_row(line)
        rows.append(dict(zip(header, values)))
    return rows
