"""The data of an application copied from one PostgreSQL database to another, schema for schema: the development base
to the production one while both live on one server of the bank (30/11/2026, Bruno: « je n'ai pour l'instant qu'un seul
serveur postgre, pour la dev et la prod »), and the same later between two servers.

Each environment is a database of its own on the server (ia_factory_dev for the development, ia_factory_prod for the
production), the schemas keep their names in both (tprm_platform, hc_monitoring, data_platform): only
DB_POSTGRES_DATABASE differs between the two .env files. PostgreSQL
reads no table of another database in SQL, so the copy holds two connections, one per database, and streams each table
from the first to the second by COPY, without a file and without holding a table in memory.

    python -m bnp_shared.transfer --from /tmp/source.env --migrations /app/migrations           # what it would do
    python -m bnp_shared.transfer --from /tmp/source.env --migrations /app/migrations --yes     # done

The target is the database of the process (its .env, then its environment variables, which win: the container of the
production), the source the one written in the --from file only (the .env of the development). Before anything is
written:
    - the two are different databases (or schemas);
    - the target database is created when it does not exist (CREATE DATABASE, when the account may; otherwise the
      statement to ask the administrator for), its schema and tables by the migrations of the application;
    - the source has every migration of this version applied, no more, the target the same ones after the upgrade;
    - the tables and columns of the two are the same;
    - the tables of the target are empty (--replace empties them, in the same transaction).
Then every table but schema_migrations is copied in the order of its foreign keys, the source read in one snapshot
(repeatable read, read only: never written), the target written in one transaction: kept whole, or nothing at all.
The counters of the identifiers (serial, identity) are set after the rows they numbered. The password of a connection
is never printed, in a message as in an error.
"""

from __future__ import annotations

import argparse
import contextlib
import logging
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from bnp_shared import config, interfaces, migrations, postgres
from bnp_shared.masking import hide

LOGGER = logging.getLogger("bnp_shared.transfer")
KEPT = "schema_migrations"  # written by the migrations of each side, never copied

# the tables of a schema (partitions are reached through their parent), their columns as the application writes them
# (a generated column is computed again by the target), and the foreign keys between two tables of the schema
TABLES = """SELECT c.relname AS name FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %s AND c.relkind IN ('r', 'p') AND NOT c.relispartition ORDER BY c.relname"""
COLUMNS = """SELECT c.relname AS tab, a.attname AS col FROM pg_attribute a JOIN pg_class c ON c.oid = a.attrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %s AND c.relkind IN ('r', 'p') AND a.attnum > 0 AND NOT a.attisdropped AND a.attgenerated = ''
ORDER BY c.relname, a.attnum"""
KEYS = """SELECT c.relname AS child, p.relname AS parent FROM pg_constraint k
JOIN pg_class c ON c.oid = k.conrelid JOIN pg_class p ON p.oid = k.confrelid
JOIN pg_namespace n ON n.oid = c.relnamespace JOIN pg_namespace pn ON pn.oid = p.relnamespace
WHERE k.contype = 'f' AND n.nspname = %s AND pn.nspname = %s AND k.conrelid <> k.confrelid"""


class TransferError(interfaces.DatabaseError):
    """The copy was refused before anything was written, or failed and wrote nothing."""


@dataclass(frozen=True)
class Side:
    """One database of the copy: where it is (never shown with its password), and the schema of the application."""

    connection: str = field(repr=False)
    schema: str
    label: str  # source or target, in the messages

    def where(self) -> str:
        """host:port/database, for the messages: never the account or the password."""
        found = _conninfo(self.connection)
        return "%s:%s/%s" % (found.get("host") or "localhost", found.get("port") or "5432", found.get("dbname") or "?")


@dataclass
class Report:
    """What the copy found, or did once done is True."""

    source: str
    target: str
    schema: str
    done: bool = False
    created_database: bool = False
    target_missing: bool = False
    migrations: List[str] = field(default_factory=list)  # applied to the target by this copy
    level: int = 0  # the last migration of both
    tables: List[Tuple[str, int]] = field(default_factory=list)  # in the order of the copy, the rows of each
    filled: List[str] = field(default_factory=list)  # tables of the target that held rows (emptied with --replace)
    counters: int = 0

    def lines(self) -> List[str]:
        head = "Copied" if self.done else "Would copy"
        out = ["%s schema %s from %s to %s." % (head, self.schema, self.source, self.target)]
        if self.created_database:
            out.append("Database created: %s." % self.target)
        elif self.target_missing:
            out.append("The target database does not exist yet: it will be created (CREATE DATABASE).")
        if self.migrations:
            out.append("Migrations %s the target: %s." % ("applied to" if self.done else "to apply to", ", ".join(self.migrations)))
        if self.level:
            out.append("Both at migration %04d." % self.level)
        if self.filled:
            out.append("%s in the target: %s." % ("Emptied first" if self.done else "Already holding rows", ", ".join(self.filled)))
        for name, rows in self.tables:
            out.append("  %-40s %d rows" % (name, rows))
        out.append(
            "%d tables, %d rows%s."
            % (len(self.tables), sum(r for _, r in self.tables), ", %d counters set" % self.counters if self.done else "")
        )
        return out


def _driver() -> Any:
    driver = postgres._module(postgres.DRIVER)
    if driver is None:
        raise postgres.DriverMissing("The PostgreSQL driver (psycopg) is not installed: install the extra postgres of the application.")
    return driver


def _conninfo(connection: str) -> Dict[str, str]:
    """The parts of a connection (host, port, dbname, user...), as libpq reads them."""
    try:
        parts = _driver().conninfo.conninfo_to_dict(postgres.for_psycopg(connection))
    except postgres.PostgresError:
        raise
    except Exception as exc:  # noqa: BLE001  (a connection libpq cannot read)
        raise TransferError("Connection not readable: %s" % hide(str(exc), *postgres._secrets(connection)), kind="setting") from exc
    return {key: str(value) for key, value in parts.items()}


def _with_database(connection: str, database: str) -> str:
    """The same server and account, another database."""
    parts = _conninfo(connection)
    parts["dbname"] = database
    return str(_driver().conninfo.make_conninfo(**parts))


def side_of(values: Mapping[str, str], schema: str, label: str) -> Side:
    """The database of a set of settings: DATABASE_URL when it is a PostgreSQL address, else the five DB_POSTGRES_*."""
    url = (values.get("DATABASE_URL") or "").strip()
    if not url.split("://")[0].lower().startswith(postgres.SCHEMES):
        try:
            url = config.postgres_url(values)
        except ValueError as exc:
            raise TransferError("%s: %s." % (label.capitalize(), exc), kind="setting") from exc
    if not url:
        raise TransferError(
            "%s: no PostgreSQL database (DB_POSTGRES_HOST... or DATABASE_URL=postgresql://...)." % label.capitalize(), kind="setting"
        )
    if not schema or not postgres.SCHEMA.match(schema):
        raise TransferError(
            "%s: schema %r, give DATABASE_SCHEMA or --schema (lower case, digits and _)." % (label.capitalize(), schema), kind="setting"
        )
    return Side(url, schema, label)


def _open(side: Side, schema: bool = True) -> Any:
    """A connection of the driver to one side, its errors in the words of the contract, without the password."""
    try:
        return postgres._connect(side.connection, side.schema if schema else None, None)
    except postgres.PostgresError:
        raise
    except Exception as exc:  # noqa: BLE001  (network, login, a database that does not exist)
        raise postgres._failure("reachable", exc, postgres._secrets(side.connection), postgres.connect_kind(str(exc))) from exc


def _rows(link: Any, query: str, params: Sequence[Any] = ()) -> List[Dict[str, Any]]:
    cursor = link.execute(query, list(params))
    if cursor.description is None:
        return []
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def _exists(side: Side) -> bool:
    """Whether the database of a side exists: a connection refused for this reason alone says no."""
    try:
        _open(side, schema=False).close()
    except interfaces.DatabaseError as exc:
        if exc.kind == "missing" and _conninfo(side.connection).get("dbname", "") in str(exc):
            return False
        raise
    return True


def _create(target: Side, source: Side) -> None:
    """CREATE DATABASE for the target, from a database of the same server the account reaches: the source when it is on
    the same server, else postgres. Refused with the statement to ask the administrator for."""
    name = _conninfo(target.connection).get("dbname", "")
    if not postgres.NAME.match(name):
        raise TransferError("Target database %r: letters, digits and _ only, to be created here." % name, kind="setting")
    here, there = _conninfo(target.connection), _conninfo(source.connection)
    same_server = (here.get("host"), here.get("port") or "5432") == (there.get("host"), there.get("port") or "5432")
    hub = Side(_with_database(target.connection, there.get("dbname", "postgres") if same_server else "postgres"), target.schema, "server")
    link = _open(hub, schema=False)
    try:
        link.autocommit = True  # CREATE DATABASE runs outside a transaction
        link.execute('CREATE DATABASE "%s"' % name)
    except Exception as exc:  # noqa: BLE001  (no right to create a database, mostly)
        raise TransferError(
            "Database %s not created (%s): ask the administrator of the server for CREATE DATABASE %s OWNER <the account of the "
            "application>, then run the copy again." % (name, hide(str(exc), *postgres._secrets(target.connection)).strip(), name),
            kind="permission",
        ) from exc
    finally:
        link.close()
    LOGGER.info("transfer: database %s created on %s", name, hub.where())


def order(tables: Sequence[str], keys: Sequence[Tuple[str, str]]) -> List[str]:
    """The tables so that each comes after those its foreign keys point to (child, parent); a cycle is refused."""
    parents: Dict[str, set[str]] = {name: set() for name in tables}
    for child, parent in keys:
        if child in parents and parent in parents:
            parents[child].add(parent)
    done: List[str] = []
    while len(done) < len(tables):
        ready = sorted(name for name in tables if name not in done and parents[name] <= set(done))
        if not ready:
            left = sorted(name for name in tables if name not in done)
            raise TransferError("Foreign keys in a cycle between %s: no order to copy them in." % ", ".join(left), kind="setting")
        done.extend(ready)
    return done


def _shape(link: Any, schema: str) -> Tuple[Dict[str, List[str]], List[Tuple[str, str]]]:
    """The tables of a schema with their columns, and its foreign keys (child, parent)."""
    columns: Dict[str, List[str]] = {row["name"]: [] for row in _rows(link, TABLES, [schema])}
    for row in _rows(link, COLUMNS, [schema]):
        if row["tab"] in columns:
            columns[row["tab"]].append(row["col"])
    columns.pop(KEPT, None)
    return columns, [(row["child"], row["parent"]) for row in _rows(link, KEYS, [schema, schema])]


def _differences(source: Dict[str, List[str]], target: Dict[str, List[str]]) -> List[str]:
    found = ["%s only in the source" % name for name in sorted(set(source) - set(target))]
    found += ["%s only in the target" % name for name in sorted(set(target) - set(source))]
    found += ["%s: columns differ" % name for name in sorted(set(source) & set(target)) if sorted(source[name]) != sorted(target[name])]
    return found


def _same_level(source: Side, target: Side, folder: Path, report: Report) -> None:
    """The source has applied exactly the files of this version; the target the same ones (after its upgrade)."""
    files = {m.number: m for m in migrations.found(folder)}
    if not files:
        raise TransferError("No migration in %s: give the folder of the application (--migrations)." % folder, kind="setting")
    database = postgres.Database(source.connection, target="Transfer source", schema=source.schema, monitored=False)
    try:
        there = migrations.applied(database)
    finally:
        database.close()
    if sorted(there) != sorted(files) or any(there[n][1].strip() != files[n].checksum for n in files):
        raise TransferError(
            "The source is at migration %04d, this version at %04d: run the same version of the application on both sides first."
            % (max(there, default=0), max(files)),
            kind="setting",
        )
    report.level = max(files)


def run(source: Side, target: Side, folder: Path, replace: bool = False, apply: bool = False) -> Report:
    """The copy (apply) or what it would do (the default: nothing written, nothing created)."""
    report = Report(source.where(), target.where(), target.schema)
    if (report.source, source.schema) == (report.target, target.schema):
        raise TransferError("Source and target are the same database and schema (%s, %s)." % (report.source, source.schema), kind="setting")
    _same_level(source, target, folder, report)
    exists = _exists(target)
    if not apply:
        if not exists:
            report.target_missing = True
            return _preview(source, report)
        database = postgres.Database(target.connection, target="Transfer target", schema=target.schema, monitored=False)
        try:
            standing = migrations.standing(database, folder)
        finally:
            database.close()
        if standing.ahead:
            raise TransferError("The target is at a later migration than this version (%s)." % standing.ahead, kind="setting")
        if standing.pending:
            report.migrations = standing.pending
            return _preview(source, report)
        return _copy(source, target, report, replace, apply)
    if not exists:
        _create(target, source)
        report.created_database = True
    database = postgres.Database(target.connection, target="Transfer target", schema=target.schema, monitored=False)
    try:
        upgrade = migrations.upgrade(database, folder)
    finally:
        database.close()
    if upgrade.ahead:
        raise TransferError("The target is at a later migration than this version (%s)." % upgrade.ahead, kind="setting")
    report.migrations = upgrade.applied
    return _copy(source, target, report, replace, apply)


def _preview(source: Side, report: Report) -> Report:
    link = _open(source)
    try:
        link.read_only = True
        columns, keys = _shape(link, source.schema)
        report.tables = [(name, _count(link, source.schema, name)) for name in order(list(columns), keys)]
    finally:
        link.close()
    return report


def _count(link: Any, schema: str, table: str) -> int:
    return int(_rows(link, "SELECT count(*) AS n FROM %s" % postgres.quoted("%s.%s" % (schema, table)))[0]["n"])


def _copy(source: Side, target: Side, report: Report, replace: bool, apply: bool) -> Report:
    reader, writer = _open(source), _open(target)
    try:
        reader.isolation_level = _driver().IsolationLevel.REPEATABLE_READ  # one snapshot for every table
        reader.read_only = True
        theirs, keys = _shape(reader, source.schema)
        ours, _ = _shape(writer, target.schema)
        differ = _differences(theirs, ours)
        if differ:
            raise TransferError("The tables differ between source and target: %s." % "; ".join(differ), kind="setting")
        tables = order(list(ours), keys)
        report.filled = [name for name in tables if _rows(writer, "SELECT EXISTS (SELECT 1 FROM %s) AS f" % _q(target, name))[0]["f"]]
        if not apply:
            report.tables = [(name, _count(reader, source.schema, name)) for name in tables]
            return report
        if report.filled and not replace:
            raise TransferError(
                "The target already holds rows in %s: nothing copied (--replace empties its tables first)." % ", ".join(report.filled),
                kind="duplicate",
            )
        if report.filled:
            writer.execute("TRUNCATE %s" % ", ".join(_q(target, name) for name in tables))
        for name in tables:
            report.tables.append((name, _table(reader, writer, source, target, name, ours[name])))
        report.counters = _counters(writer, target, tables, ours)
        writer.commit()
        report.done = True
    except BaseException as exc:
        for link in (writer, reader):
            with contextlib.suppress(Exception):  # the connection is closed below anyway
                link.rollback()
        if isinstance(exc, interfaces.DatabaseError) or not isinstance(exc, Exception):
            raise
        raise TransferError(
            "Copy failed, nothing written to the target: %s"
            % hide(str(exc), *postgres._secrets(source.connection), *postgres._secrets(target.connection)),
            kind=postgres.kind_of(str(getattr(exc, "sqlstate", "") or "")),
        ) from exc
    finally:
        reader.close()
        writer.close()
    LOGGER.info(
        "transfer: %s copied from %s to %s, %d tables, %d rows",
        target.schema,
        report.source,
        report.target,
        len(report.tables),
        sum(r for _, r in report.tables),
    )
    return report


def _q(side: Side, table: str) -> str:
    return postgres.quoted("%s.%s" % (side.schema, table))


def _table(reader: Any, writer: Any, source: Side, target: Side, name: str, columns: List[str]) -> int:
    """One table, streamed block by block from one COPY to the other: the rows copied."""
    listed = ", ".join(postgres.quoted(column, 1) for column in columns)
    out = reader.cursor()
    into = writer.cursor()
    with (
        out.copy("COPY (SELECT %s FROM %s) TO STDOUT" % (listed, _q(source, name))) as rows,
        into.copy("COPY %s (%s) FROM STDIN" % (_q(target, name), listed)) as load,
    ):
        for block in rows:
            load.write(block)
    copied = int(into.rowcount)
    return copied if copied >= 0 else _count(writer, target.schema, name)


def _counters(writer: Any, target: Side, tables: Sequence[str], columns: Mapping[str, List[str]]) -> int:
    """Each sequence that numbers a column (serial, identity) set after the highest value copied: the next row of the
    application does not take an identifier already used."""
    set_ = 0
    for name in tables:
        qualified = "%s.%s" % (target.schema, name)
        for column in columns[name]:
            sequence = _rows(writer, "SELECT pg_get_serial_sequence(%s, %s) AS s", [postgres.quoted(qualified), column])[0]["s"]
            if not sequence:
                continue
            top = _rows(writer, "SELECT max(%s) AS m FROM %s" % (postgres.quoted(column, 1), postgres.quoted(qualified)))[0]["m"]
            _rows(writer, "SELECT setval(%s, %s, %s)", [sequence, top if top is not None else 1, top is not None])
            set_ += 1
    return set_


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m bnp_shared.transfer",
        description="Copy the data of an application from another PostgreSQL database (--from) to the one of this process.",
    )
    parser.add_argument("--from", dest="source", required=True, help="the .env file of the source (the development)")
    parser.add_argument("--to", dest="target", help="the .env file of the target (default: .env here, then the environment)")
    parser.add_argument("--migrations", required=True, help="the migrations folder of the application (/app/migrations)")
    parser.add_argument("--schema", help="the schema of the application (default: DATABASE_SCHEMA of the target)")
    parser.add_argument("--replace", action="store_true", help="empty the tables of the target first")
    parser.add_argument("--yes", action="store_true", help="do it (without it: what it would do, nothing written)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    source_file = Path(args.source)
    if not source_file.is_file():
        print("Source: no file %s." % source_file, file=sys.stderr)
        return 2
    theirs = config.read_env_file(source_file)  # the file alone: the environment of this process is the target
    ours = config.read_values(env_file=Path(args.target) if args.target else None)
    schema = (args.schema or ours.get("DATABASE_SCHEMA", "")).strip()
    try:
        source = side_of(theirs, (args.schema or theirs.get("DATABASE_SCHEMA", "") or schema).strip(), "source")
        target = side_of(ours, schema, "target")
        report = run(source, target, Path(args.migrations), replace=args.replace, apply=args.yes)
    except interfaces.DatabaseError as exc:
        print("Refused: %s" % exc, file=sys.stderr)
        return 1
    print("\n".join(report.lines()))
    if not args.yes:
        print("Nothing written. Run again with --yes to copy.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
