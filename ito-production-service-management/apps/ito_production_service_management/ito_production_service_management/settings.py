"""Settings of ITO Production Service Management: the common ones of bnp-shared (environment, sign-in, database, data
folder...) plus its own, read from the environment and the .env file.

The database is PostgreSQL only: DB_POSTGRES_HOST, _PORT, _DATABASE, _USER and _PASSWORD, or
DATABASE_URL=postgresql://..., which wins; its own schema in DATABASE_SCHEMA (ito_production_service_management by
default).

Every file of the business (the register of the contracts, the masterfile of the services, the budget file) is kept in
Data Platform first, each kind in a source of its own sent by the application (DATA_<KIND>_SOURCE), feeding a business
object of Data (DATA_<KIND>_OBJECT); their names default to psm_<kind>.

Internal addresses are never written in the code: the delivery script replaces the generic placeholders with the real
values.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Mapping, Optional, Tuple

from bnp_shared.auth import normalise_login
from bnp_shared.config import CoreSettings, core_values, postgres_url, read_values, value_or

APP = "ito_production_service_management"
SCHEMA = "ito_production_service_management"  # its own schema on the PostgreSQL of the bank (DATABASE_SCHEMA)
# The kinds of file loaded through Data Platform, in the order of the screens (services/files.py says what each holds)
KINDS = ("contracts", "services", "budget", "recharges", "entities")


@dataclass(frozen=True)
class Settings(CoreSettings):
    app: str = APP
    hub_url: str = ""  # IA Project Hub (HUB_URL): theme.js reads the season of the Seasonal theme there (kit 0.13.0)
    database_url: str = ""  # DATABASE_URL, or built from DB_POSTGRES_* (config.postgres_url)
    database_schema: str = SCHEMA
    # The technical administrators: UIDs of the SSO, the only way to be one (TECH_ADMINS), nothing in the database
    tech_admins: Tuple[str, ...] = ()
    # Data Platform: DATA_URL and DATA_TOKEN (the token of the application in Data); for each kind of file, its source and
    # the business object it feeds there
    data_url: str = ""
    data_token: str = ""
    data_sources: Dict[str, str] = field(default_factory=dict)
    data_objects: Dict[str, str] = field(default_factory=dict)
    # The sheet of the catalogue of the services that is the activity's (CATALOGUE_SHEET): the other lines of business
    # have a sheet each, out of scope
    catalogue_sheet: str = "ITO Production"

    def source_of(self, kind: str) -> str:
        return self.data_sources.get(kind) or "psm_" + kind

    def object_of(self, kind: str) -> str:
        return self.data_objects.get(kind) or "psm_" + kind


def logins(raw: str) -> Tuple[str, ...]:
    """TECH_ADMINS: logins separated by commas, semicolons or spaces, as the SSO gives them; each one once."""
    out = []
    for word in re.split(r"[,;\s]+", raw or ""):
        login = normalise_login(word)
        if login and login not in out:
            out.append(login)
    return tuple(out)


def load_settings(environ: Optional[Mapping[str, str]] = None, env_file: Optional[Path] = None) -> Settings:
    """Build the settings. Real environment variables win over the .env file."""
    values = read_values(environ, env_file)
    core = core_values(APP, values)
    core["database_url"] = value_or(values.get("DATABASE_URL", ""), "").strip() or postgres_url(values)
    core["database_schema"] = core.get("database_schema") or SCHEMA

    def named(kind: str, what: str) -> str:
        return value_or(values.get("DATA_%s_%s" % (kind.upper(), what), ""), "").strip()

    return Settings(
        **core,
        hub_url=(values.get("HUB_URL") or "").strip(),
        tech_admins=logins(values.get("TECH_ADMINS") or ""),
        data_url=(values.get("DATA_URL") or "").strip().rstrip("/"),
        data_token=(values.get("DATA_TOKEN") or "").strip(),
        data_sources={kind: named(kind, "SOURCE") for kind in KINDS if named(kind, "SOURCE")},
        data_objects={kind: named(kind, "OBJECT") for kind in KINDS if named(kind, "OBJECT")},
        catalogue_sheet=(values.get("CATALOGUE_SHEET") or "").strip() or "ITO Production",
    )
