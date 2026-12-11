"""The counters that number the rows (serial, identity), lot 99 (03/12/2026): a copy of the data made outside the
application may leave one behind the rows it numbers, and every new row is then refused (duplicate key: a comment that
cannot be saved). Looked at when the server starts and by init-db, set after the last row, never back."""

from __future__ import annotations

from typing import List, Tuple

from bnp_shared.postgres import quoted
from bnp_shared.sql_access import Reader
from ito_production_service_management.services.context import Work

_OWNED = """SELECT n.nspname AS space, t.relname AS name, a.attname AS col, quote_ident(sn.nspname) || '.' || quote_ident(s.relname) AS seq
FROM pg_class s JOIN pg_namespace sn ON sn.oid = s.relnamespace
JOIN pg_depend d ON d.objid = s.oid AND d.classid = 'pg_class'::regclass AND d.deptype IN ('a', 'i')
JOIN pg_class t ON t.oid = d.refobjid JOIN pg_namespace n ON n.oid = t.relnamespace
JOIN pg_attribute a ON a.attrelid = t.oid AND a.attnum = d.refobjsubid
WHERE s.relkind = 'S' AND n.nspname = current_schema() ORDER BY t.relname"""


def behind(session: Reader) -> List[Tuple[str, str, int]]:
    """Each counter whose next number is already taken: its table, its name, the highest number held."""
    out: List[Tuple[str, str, int]] = []
    for row in session.read(_OWNED):
        table, column = quoted(row["name"], 1), quoted(row["col"], 1)
        # names read in the catalogue of the database, never typed by anybody
        held = session.read(
            "SELECT max(%s) AS top, (SELECT CASE WHEN is_called THEN last_value ELSE last_value - 1 END FROM %s) AS at FROM %s"  # noqa: S608
            % (column, row["seq"], table)
        )[0]
        if held["top"] is not None and held["top"] > held["at"]:
            out.append((row["name"], row["seq"], int(held["top"])))
    return out


def set_right(session: Work) -> List[str]:
    """Every counter behind set after the last row of its table; the tables concerned."""
    found = behind(session)
    for _, seq, top in found:
        session.execute("SELECT setval(%s, %s)", [seq, top])
    return [name for name, _, _ in found]
