"""Where the database of an application stands against its Alembic migrations, and init-db that never stops on a
database a later version migrated.

Back to an older version (30/10/2026, IA Project Hub on the server of the bank taken from the delivery 262 back to
257): the database was at a revision 257 did not know; « alembic upgrade head » stopped on « Can't locate revision »,
the container stopped. Since then an application calls upgrade() in place of command.upgrade(config, "head"):

    ahead     the revisions the database is at and this version does not know: a later version migrated it. Then
              nothing is migrated and nothing dropped, a warning goes to the technical log, and the application
              starts on it; going forward again finds the database as it was. This holds because a migration only
              adds (a table, a nullable column or one with a server default): each application has a test that
              refuses a migration that drops, renames or alters.

Never a downgrade to go back: it would drop what the later version added, and its data with it (Bruno: « préserver
l'intégrité des données »).

The configuration is the one the application passes to Alembic (script_location and sqlalchemy.url set); the version
table is its own (alembic_version_<application>), the same as its migrations/env.py. Alembic is imported only when
called: the application has it, the shared layer does not need it.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, List

from bnp_shared.db import make_engine

if TYPE_CHECKING:
    from alembic.config import Config

LOG = logging.getLogger("bnp_shared.schema")


def known(config: Config) -> List[str]:
    """The revisions of this version, the head first."""
    from alembic.script import ScriptDirectory

    return [script.revision for script in ScriptDirectory.from_config(config).walk_revisions()]


def current(config: Config, version_table: str) -> List[str]:
    """The revisions the database is at; none for a new database."""
    from alembic.runtime.migration import MigrationContext

    engine = make_engine(config.get_main_option("sqlalchemy.url") or "")
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(connection, opts={"version_table": version_table})
            return list(context.get_current_heads())
    finally:
        engine.dispose()


def ahead(config: Config, version_table: str) -> List[str]:
    """The revisions the database is at that this version does not know (a later version migrated it), with a warning
    in the technical log; none when this version can migrate it."""
    mine = known(config)
    later = [revision for revision in current(config, version_table) if revision not in mine]
    if later:
        LOG.warning(
            "Database at %s, unknown to this version (it knows up to %s): a later version migrated it. "
            "Started without migrating; nothing is dropped.",
            ", ".join(later),
            mine[0] if mine else "nothing",
        )
    return later


def upgrade(config: Config, version_table: str) -> List[str]:
    """command.upgrade(config, "head"), unless a later version migrated the database: then nothing is migrated,
    nothing dropped, and the unknown revisions are returned (none after a migration)."""
    from alembic import command

    later = ahead(config, version_table)
    if not later:
        command.upgrade(config, "head")
    return later
