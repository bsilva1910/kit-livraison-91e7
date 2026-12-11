"""Server diagnostic: what the workstation or the server has, and what it is missing. Changes nothing."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Mapping, Optional, Tuple

from bnp_shared import diagnostics as shared
from bnp_shared import interfaces, sso
from bnp_shared.config import NO_SECRET, read_env_file
from bnp_shared.masking import hide
from ito_production_service_management.services import backup, counters
from ito_production_service_management.services.access import BPE
from ito_production_service_management.settings import Settings

OK, WARN, FAIL = "ok", "warning", "failed"


@dataclass(frozen=True)
class Check:
    name: str
    state: str
    detail: str


def run_checks(settings: Settings) -> List[Check]:
    signed = sign_in(settings)
    checks = [Check("Environment", OK, settings.env), signed, *discovery(settings, signed), tech_admins(settings)]
    checks.append(
        Check(
            "Secret key",
            FAIL if settings.secret_key == NO_SECRET and settings.is_production else (WARN if settings.secret_key == NO_SECRET else OK),
            "not set" if settings.secret_key == NO_SECRET else "set",
        )
    )
    reached = shared.database_check(settings, "psm_people")
    checks.append(Check(reached.name, OK if reached.status == shared.OK else FAIL, reached.detail))
    if reached.status != shared.OK:
        checks.append(backups(settings))
        checks.append(variables())
        return checks
    checks.append(database_schema(settings))
    try:
        from bnp_shared.sql_store import open_database

        database = open_database(settings)
        try:
            people = int(database.read("SELECT count(*) AS n FROM psm_people")[0]["n"])
            kept = database.read("SELECT data_source, data_load FROM psm_loads WHERE data_load IS NOT NULL AND undone_at IS NULL")
            due = int(database.read("SELECT count(*) AS n FROM psm_loads WHERE data_withdraw_due")[0]["n"])
            held = database.read("SELECT login FROM psm_roles WHERE role = %s AND ended_at IS NULL", [BPE])
            late = counters.behind(database)
        finally:
            database.close()
        checks.append(
            Check(
                "Counters",
                FAIL if late else OK,
                "behind the rows they number, a new row is refused: %s; restart the application" % ", ".join(name for name, _, _ in late)
                if late
                else "each after the rows it numbers",
            )
        )
        both = sorted({r["login"] for r in held} & set(settings.tech_admins))
        checks.append(
            Check(
                "People",
                OK if people else FAIL,
                "%d declared" % people
                if people
                else "nobody declared: run ito-production-service-management seed-demo, or ... first-admin <login>",
            )
        )
        if both:  # two different people (BOTH_ADMINS): these are BPE only
            checks.append(
                Check(
                    "Two administrators in one",
                    WARN,
                    "%s: BPE and named in TECH_ADMINS, opens as Tech Admin only; take BPE away on"
                    " People, or take the UID out of TECH_ADMINS" % ", ".join(both),
                )
            )
        checks.append(data_platform(settings, [(r["data_source"], r["data_load"]) for r in kept], due))
    except interfaces.DatabaseError as exc:
        checks.append(Check("Database", FAIL, shared.failure(exc)))
    except Exception as exc:  # noqa: BLE001  the point of a diagnostic is to report whatever went wrong
        checks.append(Check("Database", FAIL, type(exc).__name__))
    checks.append(backups(settings))
    checks.append(variables())
    return checks


def database_schema(settings: Settings) -> Check:
    """Where the database stands against the SQL files of this version (bnp_shared.migrations): up to date, behind, or
    migrated by a later version (this one started without migrating, 30/10/2026). Its states are this module's."""
    from ito_production_service_management import jobs  # jobs reads this module

    found = shared.migrations_standing(settings, jobs.MIGRATIONS)
    return Check(found.name, {shared.OK: OK, shared.WARNING: WARN}.get(found.status, FAIL), found.detail)


def backups(settings: Settings, now: Optional[datetime] = None) -> Check:
    """How many copies of the database are kept, and how old the last one is (services/backup.py)."""
    name = "Backups"
    found = backup.copies(settings)
    if not found:
        return Check(
            name,
            WARN,
            "no copy yet in %s: the application takes one a day, or ito-production-service-management backup" % backup.folder(settings),
        )
    age = (now or datetime.now()) - found[0].taken_at
    state = OK if age.days < 2 else WARN
    return Check(
        name,
        state,
        "%d kept in %s, last %s (%s)"
        % (len(found), backup.folder(settings), found[0].taken_at.strftime("%d/%m/%Y %H:%M"), found[0].reason),
    )


def data_platform(settings: Settings, kept: List[Tuple[str, int]], due: int) -> Check:
    """Lot 92: Data Platform set, and holding each load of the files loaded here (not undone), nothing more due."""
    from ito_production_service_management.services import data_platform as data

    name = "Data Platform"
    try:
        store = data.store_of(settings)
    except data.DataError as exc:
        return Check(name, FAIL, str(exc))
    try:
        missing = data.missing(store, kept)
    except Exception as exc:  # noqa: BLE001  the point of a diagnostic is to report whatever went wrong
        return Check(name, FAIL, "%s does not answer: %s" % (settings.data_url or "Data", type(exc).__name__))
    if missing:
        return Check(name, FAIL, "load(s) of files loaded here no longer in Data: %s" % ", ".join("%s %d" % m for m in missing))
    if due:
        return Check(name, WARN, "%d file(s) undone still to withdraw from Data (tried every hour)" % due)
    return Check(name, OK, "%d file(s) loaded here, each held by Data" % len(kept))


def tech_admins(settings: Settings) -> Check:
    """TECH_ADMINS (07/10/2026): who opens an empty database and loads the files, and since 01/12/2026 the only way to
    be a technical administrator, with nothing in the base (as GovCo). The line bears the name of the setting in every
    application: the UIDs read, otherwise none; empty is a warning outside production and a failure in production."""
    if settings.tech_admins:
        return Check("TECH_ADMINS", OK, ", ".join(settings.tech_admins))
    return Check("TECH_ADMINS", FAIL if settings.is_production else WARN, "none")


def sign_in(settings: Settings) -> Check:
    """View as (no SSO, development only), or the SSO of the bank: does it answer, and the address to register."""
    if settings.auth_mode != "sso":
        return Check("Sign-in", WARN, "View as (AUTH_MODE=choose): no SSO, development only")
    status, detail = sso.diagnose(settings)
    state = {sso.OK: OK, sso.WARNING: WARN}.get(status, FAIL)
    return Check("Sign-in", state, "SSO: %s" % detail)


def discovery(settings: Settings, signed: Check) -> List[Check]:
    """The address sso_cib reads the endpoints and keys of the identity provider from (13/10/2026): the first thing to
    compare with what the team of the SSO gives when the sign-in fails. Same state as the sign-in line."""
    if settings.auth_mode != "sso":
        return []
    return [Check("SSO discovery", signed.state, "sso_cib reads %s" % hide(sso.discovery_url(settings)))]


# The list of the variables: .env.example, beside the code on the workstation and in the image (/app)
EXAMPLE = Path(__file__).resolve().parents[3] / ".env.example"
_LINE = re.compile(r"^\s*(#\s*)?([A-Z][A-Z0-9_]+)=([^#]*?)\s*(?:\((machine, )?si ([A-Z][A-Z0-9_]+)=([^)]*)\))?\s*$")
_SECRET = re.compile(r"SECRET|PASSWORD|PWD|TOKEN|PRIVATE")


def example_variables(path: Path = EXAMPLE) -> Dict[str, Tuple[str, str, str]]:
    """KEY -> (value proposed, the variable it depends on, the value that asks for it): an active line of
    .env.example, or a commented one with its note "(si AUTH_MODE=sso)". The other comments are text."""
    found: Dict[str, Tuple[str, str, str]] = {}
    if not path.is_file():
        return found
    for raw in path.read_text(encoding="utf-8").splitlines():
        match = _LINE.match(raw)
        if match and (not match.group(1) or match.group(5)):
            found[match.group(2)] = (match.group(3).strip(), match.group(5) or "", (match.group(6) or "").strip())
    return found


def variables(environ: Optional[Mapping[str, str]] = None, env_file: Optional[Path] = None, example: Path = EXAMPLE) -> Check:
    """The variables of .env.example that this machine does not set (the kit owner, 08/10/2026: "comment il sait qu'il y a de
    nouvelles variables ?"): a delivery that brings one tells the server here. Set, even empty, is set: the
    application then takes what is written. Never a value of a secret."""
    listed = example_variables(example)
    if not listed:
        return Check("Variables", WARN, ".env.example not found: nothing to compare with")
    seen: Dict[str, str] = read_env_file(env_file if env_file is not None else Path(".env"))
    seen.update(os.environ if environ is None else environ)
    missing = []
    for key, (proposed, depends, wanted) in listed.items():
        if key in seen:
            continue
        if depends and seen.get(depends, listed.get(depends, ("",))[0]).strip().lower() != wanted.lower():
            continue  # asked for only with another setting (the SSO, for one), which is not chosen
        shown = "a value" if _SECRET.search(key) else (proposed or "empty")
        missing.append("%s (.env.example: %s)" % (key, shown))
    if not missing:
        return Check("Variables", OK, "the %d of .env.example are set or not needed here" % len(listed))
    return Check(
        "Variables",
        WARN,
        "not set, the application takes its own default: %s. Write each one in the "
        ".env-dev of the server or the .env of the workstation (KEY= is enough once looked at)" % "; ".join(missing),
    )


def render(checks: List[Check], as_json: bool = False) -> str:
    if as_json:
        return json.dumps([{"name": c.name, "state": c.state, "detail": c.detail} for c in checks], indent=2)
    width = max(len(c.name) for c in checks)
    return "\n".join("%-*s  %-8s  %s" % (width, c.name, c.state.upper(), c.detail) for c in checks)


def exit_code(checks: List[Check]) -> int:
    return 1 if any(c.state == FAIL for c in checks) else 0
