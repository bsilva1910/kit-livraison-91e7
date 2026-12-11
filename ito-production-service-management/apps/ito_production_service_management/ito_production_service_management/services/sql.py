"""Small helpers for the SQL the services write through the contract (lot 80, 25/11/2026). The values always go in the
params (%s), never into the SQL; a name of a table or a column is one of ITO Production Service Management, written in the code.

PostgreSQL differs from SQLite in a few ways the services keep in mind:
- LIKE tells capitals apart: like() and ILIKE search as SQLite did (it did not, for the letters a to z);
- a text is never longer than its column: every one is text, without a length (migrations/0001_initial.sql);
- NULL comes last in an ascending ORDER BY (first in SQLite): write NULLS FIRST where the order mattered;
- a few names of columns are words of SQL: "end", "check", "current", quoted in the SQL written by hand.
"""

from __future__ import annotations


def like(text: str, start: bool = True, end: bool = True) -> str:
    """A text searched in a column by LIKE or ILIKE, its % and _ taken as they are: anywhere in it by default; at its
    start only (start=False: nothing before)."""
    plain = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return ("%" if start else "") + plain + ("%" if end else "")
