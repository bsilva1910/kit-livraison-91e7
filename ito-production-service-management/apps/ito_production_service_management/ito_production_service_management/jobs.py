"""Command line used by the installer and by the scheduler.

ito-production-service-management init-db       create or upgrade the database (migrations/*.sql, bnp_shared.migrations); a database a
                    later version migrated is left as it is, and the application starts on it
ito-production-service-management first-admin   declare a person and their role (--role bpe by default; never Tech Admin, which only the
                    setting TECH_ADMINS gives)
ito-production-service-management seed-demo     create the database if needed, then declare the fictive people, one per role (refused in
                    production); the data of the business is never invented, it comes from the files loaded
                    --if-empty: only when nobody is declared yet, so that it can run at every start
                    --replace: put the fictive people back over fictive people only, after a copy of the database
                    --empty: no fictive person at all, the person TECHADMIN alone (Tech Admin when TECH_ADMINS names it)
ito-production-service-management backup        a copy of the database now, in DATA_DIR/backups
ito-production-service-management restore       list the copies; restore NAME --yes puts one back (the database replaced is copied first)
ito-production-service-management reset         outside production: reset --yes empties every table, the journal with them (after a copy),
                    then writes the fictive data (--empty: with the technical administrator alone)
ito-production-service-management new-secret    print a new SECRET_KEY
ito-production-service-management check         diagnostic: settings, database, people (changes nothing)
"""

from __future__ import annotations

import argparse
import secrets
import sys
from pathlib import Path
from typing import Callable, Dict, List, Optional

from bnp_shared import logs, migrations
from ito_production_service_management import demo_data, diagnostics
from ito_production_service_management.services import access, admin, backup, business, counters, data_platform, files, journal, snapshot
from ito_production_service_management.services.context import ServiceContext, build_context, database_of, database_session
from ito_production_service_management.settings import Settings, load_settings

ROOT = Path(__file__).resolve().parents[3]
MIGRATIONS = ROOT / "migrations"  # 0001_initial.sql, then the files that only add (LIVREES.txt lists the delivered ones)


def init_db(ctx: ServiceContext) -> List[int]:
    """The database up to date; returns the numbers of the files it holds that this version does not know (a later
    version migrated it: back to an older version, 30/10/2026). Then nothing is migrated, nothing dropped: the
    application starts on it, and the later version finds it as it was."""
    database = database_of(ctx)
    standing = migrations.standing(database, MIGRATIONS)
    if standing.current and standing.pending and not standing.ahead:
        kept = backup.take(ctx.settings, backup.BEFORE_MIGRATION, database=database)
        if kept is not None:
            print("Copy of the database before the migration: %s" % kept.path)
    later = migrations.upgrade(database, MIGRATIONS).ahead
    with database_session(ctx) as session:
        behind = counters.set_right(session)  # a copy of the data made elsewhere may leave a counter behind
        if behind:
            print("Counters set after the rows they number: %s" % ", ".join(behind))
        if not later:  # Tech Admin comes from TECH_ADMINS alone: a line left in the base taken away
            done = admin.retire_tech_admin_lines(session, ctx)
            if done:
                print("Tech Admin taken away from the base (it comes from TECH_ADMINS only): %s" % ", ".join(done))
    return later


def restore(ctx: ServiceContext, name: str, sure: bool) -> int:
    settings = ctx.settings
    if not name:
        found = backup.copies(settings)
        print("\n".join(backup.describe(c) for c in found) if found else "No copy in %s." % backup.folder(settings))
        return 0
    chosen = backup.find(settings, name)
    if not sure:
        print(
            "This puts back the database as it was on %s (%s). The database as it is now is copied first.\n"
            "Stop the application, then run again with --yes." % (chosen.taken_at.strftime("%d/%m/%Y %H:%M"), chosen.reason)
        )
        return 1
    init_db(ctx)  # the tables exist before the rows go back
    before = backup.restore(settings, name, database=database_of(ctx))
    with database_session(ctx) as session:
        journal.record(
            session,
            at=ctx.clock.now(),
            actor="cli",
            action="database.restore",
            entity="database",
            entity_id=name,
            details={"replaced_kept_in": before.name},
        )
    print("Database put back from %s. The one replaced is kept in %s." % (name, before.name))
    return 0


def seed_demo(ctx: ServiceContext, if_empty: bool, replace: bool, empty: bool = False) -> int:
    settings = ctx.settings
    if settings.is_production:
        print("Error: the fictive data is refused in production.")
        return 1
    init_db(ctx)  # the fictive data empties the tables first: on a fresh database they do not exist yet
    with database_session(ctx) as session:
        if access.anybody_declared(session):
            # A database can exist and hold nobody (a first start cut short, an earlier empty init-db): the sign-in
            # list is then empty and nobody can get in. --if-empty fills only that case, and never a base where
            # somebody is declared, because the fictive data empties the tables first.
            if if_empty:
                print("People already declared: nothing written.")
                return 0
            if not replace:
                print(
                    "Error: people are declared in this database. --replace puts the fictive data back over fictive"
                    " data only, after a copy of the database."
                )
                return 1
            if not demo_data.only_fictive(session, settings.tech_admins):
                print("Error: this database holds people who are not the fictive ones: the fictive data never replaces it.")
                return 1
            kept = backup.take(settings, backup.BEFORE_DEMO, database=database_of(ctx))
            if kept is not None:
                print("Copy of the database before the fictive data: %s" % kept.path)
        if empty:
            demo_data.seed_admin(session)
        else:
            demo_data.seed(session)
    if empty:
        print("No fictive person: %s (%s) alone, to load the files and declare the others in People." % demo_data.ADMIN)
        return 0
    print("Fictive people written. The application opens as BPE-LEAD (BPE); View as switches to the others.")
    return 0


def reset(ctx: ServiceContext, sure: bool, empty: bool = False) -> int:
    """ito-production-service-management reset --yes: start again from a new database (the kit owner, 12/10/2026: "en cas de reset explicite
    on supprime la base"): every table emptied, the journal with them, after a copy; then the fictive data, or the
    technical administrator alone (empty). Refused in production."""
    settings = ctx.settings
    if settings.is_production:
        print("Error: a reset is refused in production. The database is restored from a copy: ito-production-service-management restore.")
        return 1
    if not sure:
        print(
            "This EMPTIES every table of the database, the journal with them, after a copy; the fictive data is then "
            "written. The copies of the backups folder stay. Stop the application, then run again with --yes."
        )
        return 1
    database = database_of(ctx)
    migrations.upgrade(database, MIGRATIONS)
    kept = backup.take(settings, backup.BEFORE_RESET, database=database)
    if kept is not None:
        print("Copy of the database before the reset: %s" % kept.path)
    with database_session(ctx) as session:
        deleted = sum(snapshot.counts(session).values())
        snapshot.write_all(session, {})
    print("Database emptied (%d row(s))." % deleted)
    done = seed_demo(ctx, if_empty=True, replace=False, empty=empty)
    with database_session(ctx) as session:  # after the fictive data, which starts its journal again
        journal.record(
            session,
            at=ctx.clock.now(),
            actor="cli",
            action="database.reset",
            entity="database",
            entity_id=settings.database_schema or "database",
            details={"deleted": deleted, "before": kept.name if kept else ""},
        )
    return done


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ito-production-service-management", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init-db")
    first = sub.add_parser("first-admin")
    first.add_argument("login")
    first.add_argument("--name", default="")
    first.add_argument("--email", default="")
    first.add_argument("--role", default=access.BPE, choices=sorted(r for r in access.ROLE_LABELS if r != access.TECH_ADMIN))
    seed = sub.add_parser("seed-demo")
    seed.add_argument(
        "--if-empty", action="store_true", help="write nothing if somebody is already declared (the data would be emptied first)"
    )
    seed.add_argument(
        "--replace", action="store_true", help="put the fictive people back over fictive people only, after a copy of the database"
    )
    seed.add_argument("--empty", action="store_true", help="no fictive person at all: the technical administrator TECHADMIN alone")
    sub.add_parser("backup")
    back = sub.add_parser("restore")
    back.add_argument("name", nargs="?", default="", help="the copy to put back (ito-production-service-management restore lists them)")
    back.add_argument("--yes", action="store_true", help="the application is stopped: put it back")
    again = sub.add_parser("reset")
    again.add_argument("--yes", action="store_true", help="the application is stopped: delete the database")
    again.add_argument("--empty", action="store_true", help="the new database with the technical administrator alone")
    loading = sub.add_parser("load-file", help="try, then load, a file of the business through Data Platform")
    loading.add_argument("kind", choices=business.KINDS, help="entities, services, contracts, budget or recharges")
    loading.add_argument("path", type=Path)
    loading.add_argument("--yes", action="store_true", help="load it for good once tried; without it, tried only")
    undoing = sub.add_parser("undo-load", help="undo the last load of a kind of file")
    undoing.add_argument("kind", choices=business.KINDS)
    undoing.add_argument("--yes", action="store_true")
    sub.add_parser("new-secret")
    check = sub.add_parser("check")
    check.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "new-secret":
        print(secrets.token_hex(32))
        return 0
    settings = load_settings()
    if not backup.runs_as_root():  # root would create the journal file, which the application could no longer write
        logs.setup(settings)
    if args.command == "check":
        checks = diagnostics.run_checks(settings)
        print(diagnostics.render(checks, as_json=args.json))
        return diagnostics.exit_code(checks)
    ctx = build_context(settings)
    try:
        return COMMANDS[args.command](settings, ctx, args)
    finally:
        if ctx.database is not None:
            ctx.database.close()


def _init_db(settings: Settings, ctx: ServiceContext, args: argparse.Namespace) -> int:
    later = init_db(ctx)
    print(
        "Database at %s, migrated by a later version: left as it is." % ", ".join("%04d" % n for n in later)
        if later
        else "Database up to date."
    )
    return 0


def _first_admin(settings: Settings, ctx: ServiceContext, args: argparse.Namespace) -> int:
    with database_session(ctx) as session:
        person = admin.declare(session, ctx, args.login, args.name, args.email, (args.role,))
    print("%s: %s." % (person.login, access.ROLE_LABELS[args.role]))
    return 0


def _backup(settings: Settings, ctx: ServiceContext, args: argparse.Namespace) -> int:
    kept = backup.take(settings, backup.MANUAL, database=database_of(ctx))
    print("Copy of the database: %s" % kept.path if kept else "Nothing to copy: the database holds nothing yet.")
    return 0


def _restore(settings: Settings, ctx: ServiceContext, args: argparse.Namespace) -> int:
    try:
        return restore(ctx, args.name, args.yes)
    except backup.BackupError as exc:
        print("Error: %s" % exc)
        return 1


def load_file(ctx: ServiceContext, kind: str, path: Path, sure: bool) -> int:
    """ito-production-service-management load-file <kind> <path>: the file tried (what it holds, the rows refused and to
    look at), nothing written; with --yes, loaded for good after a copy of the database, as on the screen Business
    files (journaled under cli)."""
    settings = ctx.settings
    try:
        with database_session(ctx) as session:
            tried = business.tried(session, settings, kind, path, path.name)
        print("%s: %s, %d row(s) read." % (business.LABELS[kind], path.name, tried.rows))
        for label, n in tried.parsed.counts.items():
            print("  %s: %s" % (label, n))
        for note in tried.parsed.notes:
            print("  %s, row %d: %s" % ("REFUSED" if note.level == files.REFUSED else "to look at", note.row_no, note.text))
        if not tried.loadable:
            print("Error: %d row(s) refused, nothing is loaded." % len(tried.parsed.refused))
            return 1
        if not sure:
            print("Tried, nothing written: run again with --yes to load it.")
            return 0
        kept = backup.take(settings, backup.BEFORE_LOAD, database=database_of(ctx))
        if kept is not None:
            print("Copy of the database before the load: %s" % kept.path)
        with database_session(ctx) as session:
            done = business.load(session, settings, kind, path, file_name=path.name, by="cli", at=ctx.clock.now())
    except (files.FileError, business.LoadError, data_platform.DataError, backup.BackupError) as exc:
        print("Error: %s" % exc)
        return 1
    print("Loaded: load %d, %d row(s), kept in Data Platform (%s, load %s)." % (done.id, done.rows, done.data_source, done.data_load))
    return 0


def undo_load(ctx: ServiceContext, kind: str, sure: bool) -> int:
    """ito-production-service-management undo-load <kind> --yes: the last load of the kind undone after a copy of the
    database, withdrawn from Data Platform."""
    if not sure:
        print(
            "This undoes the last load of the %s: the load before it is read again. Run again with --yes." % business.LABELS[kind].lower()
        )
        return 1
    kept = backup.take(ctx.settings, backup.BEFORE_UNDO, database=database_of(ctx))
    try:
        with database_session(ctx) as session:
            undone = business.undo(session, kind, by="cli", at=ctx.clock.now())
    except business.LoadError as exc:
        print("Error: %s" % exc)
        return 1
    with database_session(ctx) as session:
        left = data_platform.withdraw_due(session, ctx.settings)
    print(
        "Load %d (%s) undone%s; %s"
        % (
            undone.id,
            undone.file_name,
            ", copy of the database before: %s" % kept.path if kept else "",
            "withdrawn from Data Platform." if not left else "Data Platform did not answer: withdrawn at the next round.",
        )
    )
    return 0


# The commands that need the database: a new one takes its parser above and its line here
COMMANDS: Dict[str, Callable[[Settings, ServiceContext, argparse.Namespace], int]] = {
    "init-db": _init_db,
    "first-admin": _first_admin,
    "seed-demo": lambda settings, ctx, args: seed_demo(ctx, args.if_empty, args.replace, args.empty),
    "backup": _backup,
    "reset": lambda settings, ctx, args: reset(ctx, args.yes, args.empty),
    "restore": _restore,
    "load-file": lambda settings, ctx, args: load_file(ctx, args.kind, args.path, args.yes),
    "undo-load": lambda settings, ctx, args: undo_load(ctx, args.kind, args.yes),
}


if __name__ == "__main__":
    sys.exit(main())
