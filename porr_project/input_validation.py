"""Safe parsing of IDs and dates taken from URL query strings and form data.

Query parameters such as ``?company=abc`` or ``?from_date=2025-02-30`` must never
reach the ORM or ``int()`` unchecked: they raise ValueError and turn into HTTP 500
errors (and full debug pages while DEBUG is on). ``str.isdigit()`` is not a safe
check either — it accepts characters such as "²" that ``int()`` rejects.
"""
import re

from django.utils.dateparse import parse_date

_ASCII_ID = re.compile(r"[0-9]{1,18}")


def clean_id(value):
    """Return a canonical string of ASCII digits for a valid positive ID, else ""."""
    text = str(value if value is not None else "").strip()
    if not _ASCII_ID.fullmatch(text):
        return ""
    number = int(text)
    return str(number) if number > 0 else ""


def clean_ids(values):
    """Keep only valid IDs from a list (e.g. ``request.GET.getlist(...)``), as strings."""
    return [cleaned for cleaned in (clean_id(value) for value in values or []) if cleaned]


def clean_date(value):
    """Parse YYYY-MM-DD; return None for empty, malformed or impossible dates."""
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return parse_date(text)
    except ValueError:  # well-formed but impossible, e.g. 2025-02-30
        return None
