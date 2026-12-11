"""Shared fixtures: a PostgreSQL database per test (tests/pg.py), the fictive data, and a signed-in browser."""

from __future__ import annotations

import time
from datetime import date
from pathlib import Path
from typing import Iterator, Optional

import pytest
from fastapi.testclient import TestClient

from bnp_shared.auth import session_value
from bnp_shared.clock import Clock
from ito_production_service_management import demo_data
from ito_production_service_management.services import data_platform
from ito_production_service_management.services.context import ServiceContext, transaction
from ito_production_service_management.settings import Settings
from ito_production_service_management.ui_web.app import create_app
from tests import pg

TODAY = date(2026, 9, 29)  # the date of the demonstration, as in the prototype
SIGNED_AT = int(time.time())  # when every test browser signed in: the CSRF token is bound to that cookie
EMPTY = pg.RUN + "_empty"  # every table of ITO Production Service Management, nothing in them
TEMPLATE = pg.RUN + "_template"  # and the fictive data, written once for the whole run


def make_settings(folder: Path, database_url: str = "", **overrides: object) -> Settings:
    values: dict = dict(
        env="dev",
        database_url=database_url,
        database_schema=pg.SCHEMA,
        today=TODAY,
        auth_mode="choose",
        secret_key="test-secret-key",
        data_dir=str(folder),
        tech_admins=("TECHADMIN",),  # Tech Admin comes from the setting alone (01/12/2026): the fictive one is named here
    )
    values.update(overrides)
    return Settings(**values)


@pytest.fixture(scope="session")
def templates() -> Iterator[str]:
    """The two databases every test copies: one with every table and nothing in them, one with the fictive data too.
    First, what runs stopped before their end left on the server (pg.sweep)."""
    pg.sweep()
    database = pg.migrated(EMPTY)
    database.close()
    pg.create(TEMPLATE, template=EMPTY)
    database = pg.database(TEMPLATE)
    with transaction(database) as work:
        demo_data.seed(work)
    database.close()
    yield TEMPLATE
    pg.drop(TEMPLATE)
    pg.drop(EMPTY)


@pytest.fixture()
def base(templates: str) -> Iterator[str]:
    """The database of the test, empty: dropped after it. The fixture seeded fills it with the fictive data."""
    name = pg.name("t")
    pg.create(name, template=EMPTY)
    yield name
    pg.drop(name)


@pytest.fixture()
def settings(tmp_path: Path, base: str) -> Settings:
    return make_settings(tmp_path, pg.address(base))


@pytest.fixture()
def ctx(settings: Settings, base: str) -> Iterator[ServiceContext]:
    made = ServiceContext(settings, Clock(settings.today), pg.database(base, pool=4))
    yield made
    if made.database is not None:
        made.database.close()


@pytest.fixture()
def session(ctx: ServiceContext) -> Iterator[pg.Unit]:
    """The transaction of the test: commit() along the way so that the screens, in their own transactions, see what it
    wrote; committed at the end."""
    unit = pg.Unit(ctx.database)  # type: ignore[arg-type]
    yield unit
    unit.close()


@pytest.fixture()
def seeded(ctx: ServiceContext, base: str, templates: str) -> Iterator[pg.Unit]:
    """The database of the test, filled with the fictive data: copied whole from the template."""
    assert ctx.database is not None
    ctx.database.close()
    pg.create(base, template=templates)
    ctx.database = pg.database(base, pool=4)
    unit = pg.Unit(ctx.database)
    yield unit
    unit.close()


@pytest.fixture()
def app(settings: Settings, ctx: ServiceContext, seeded: pg.Unit):
    return create_app(settings, ctx)


@pytest.fixture()
def client(app) -> Iterator[TestClient]:
    with TestClient(app) as opened:
        yield opened


def sign_in(client: TestClient, settings: Settings, login: str) -> None:
    client.cookies.set(settings.session_cookie, session_value(settings, login, SIGNED_AT))


BPE_LOGIN, OWNER, TECH = "BPE-LEAD", "SO-HOSTING", "TECHADMIN"  # the fictive people of demo_data


@pytest.fixture()
def bpe_client(client: TestClient, settings: Settings) -> TestClient:
    """The BPE: Contracts, Budget, People and Audit."""
    sign_in(client, settings, BPE_LOGIN)
    return client


@pytest.fixture()
def owner_client(client: TestClient, settings: Settings) -> TestClient:
    """A Service Owner: Contracts and Budget, read only."""
    sign_in(client, settings, OWNER)
    return client


@pytest.fixture()
def tech_client(client: TestClient, settings: Settings) -> TestClient:
    """The technical administrator: Data loading, People, Audit, Logs."""
    sign_in(client, settings, TECH)
    return client


def csrf_of(settings: Settings, login: str, client: Optional[TestClient] = None) -> str:
    """The token of the forms of this person: for the cookie sign_in set, or for the cookie the browser holds now (a
    browser that went through View as or the SSO callback)."""
    from ito_production_service_management.services.access import User
    from ito_production_service_management.ui_web.deps import csrf_token

    cookie = client.cookies.get(settings.session_cookie) if client is not None else None
    cookie = (cookie or "").strip('"')  # the browser keeps the quotes Set-Cookie puts around a value ending in "="
    return csrf_token(settings, User(login, login, "", frozenset()), cookie or session_value(settings, login, SIGNED_AT))


@pytest.fixture()
def server_base(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[str]:
    """A new database with nothing in it, named by the environment as on a server (DATABASE_URL, DATABASE_SCHEMA): what
    the commands of jobs.py read. Dropped after the test."""
    name = pg.name("server")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("DATABASE_URL", pg.create(name))
    monkeypatch.setenv("DATABASE_SCHEMA", pg.SCHEMA)
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ENVIRONMENT", "DEV")
    yield name
    pg.drop(name)


@pytest.fixture(autouse=True)
def data_store() -> Iterator[data_platform.MemoryStore]:
    """Every file loaded by a test goes through Data (lot 92): a store of the tests stands for it, empty at each test."""
    store = data_platform.MemoryStore()
    data_platform.use(store)
    yield store
    data_platform.use(None)
