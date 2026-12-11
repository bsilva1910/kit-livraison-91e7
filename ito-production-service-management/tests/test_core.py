"""Settings, identity and the technical journal: the shared base every screen sits on."""

from __future__ import annotations

import logging
import time

import pytest

from bnp_shared import auth as identity
from bnp_shared import logs
from bnp_shared import masking as hiding
from bnp_shared.config import NO_SECRET
from ito_production_service_management.settings import Settings, load_settings

SSO = {"OIDC_ISSUER_URL": "https://idp.example", "OIDC_CLIENT_ID": "ito_production_service_management", "OIDC_CLIENT_SECRET": "s"}


@pytest.mark.exigence("EX-039")
def test_the_settings_are_read_from_a_file_without_running_it(tmp_path):
    (tmp_path / ".env").write_text('ENVIRONMENT=UAT\n# a comment\nDATABASE_URL="postgresql://u:p@db/x"\n\nbroken line\n', encoding="utf-8")
    settings = load_settings({}, tmp_path / ".env")
    assert settings.env == "uat" and settings.database_url == "postgresql://u:p@db/x"


@pytest.mark.exigence("EX-039")
def test_the_environment_wins_over_the_file(tmp_path):
    (tmp_path / ".env").write_text("ENVIRONMENT=UAT\n", encoding="utf-8")
    assert load_settings(dict(SSO, ENVIRONMENT="PROD", SECRET_KEY="k"), tmp_path / ".env").env == "prod"


@pytest.mark.exigence("EX-039")
def test_a_placeholder_left_by_the_delivery_counts_as_empty(tmp_path):
    # Le jeton s'ecrit en deux morceaux : ecrit en entier, le script de livraison le prendrait pour une valeur a
    # renseigner sur le poste et la reclamerait sur la page du kit.
    left_alone = "__CONTACT" + "_MAIL__"
    settings = load_settings({"CONTACT_MAIL": left_alone}, tmp_path / "none.env")
    assert settings.contact_mail == "contact-team@groupe.example"


@pytest.mark.exigence("EX-040")
def test_production_refuses_what_would_let_anybody_in(tmp_path):
    missing = tmp_path / "none.env"
    for bad in ({"AUTH_MODE": "choose"}, {"AUTH_MODE": "password"}, {"AUTH_MODE": "header"}):
        with pytest.raises(ValueError):
            load_settings(dict(bad, ENVIRONMENT="PROD"), missing)


@pytest.mark.exigence("EX-039")
def test_the_sign_in_mode_follows_the_environment_when_nothing_is_said(tmp_path):
    """A workstation shows the list of people; a server expects the SSO. Nothing falls back to a bare sign-in page."""
    missing = tmp_path / "none.env"
    assert load_settings({}, missing).auth_mode == "choose"
    with pytest.raises(ValueError, match="SECRET_KEY"):  # the SSO was chosen: the missing key stops it first
        load_settings({"ENVIRONMENT": "PROD"}, missing)
    with pytest.raises(ValueError, match="OIDC_ISSUER_URL"):  # then what the registration with the SSO gives
        load_settings({"ENVIRONMENT": "PROD", "SECRET_KEY": "a-real-key"}, missing)
    assert load_settings(dict(SSO, ENVIRONMENT="PROD", SECRET_KEY="a-real-key"), missing).auth_mode == "sso"


@pytest.mark.exigence("EX-039")
def test_an_old_env_file_that_asks_for_the_password_page_gets_the_list(tmp_path):
    """The shared-password page is gone. A .env written before keeps working on a workstation, with the list."""
    old = tmp_path / "old.env"
    old.write_text("AUTH_MODE=password\nAPP_PASSWORD=fictive-local-password\n", encoding="utf-8")
    assert load_settings({}, old).auth_mode == "choose"
    with pytest.raises(ValueError, match="AUTH_MODE=sso"):
        load_settings({"ENVIRONMENT": "PROD", "SECRET_KEY": "a-real-key"}, old)
    old.write_text("AUTH_MODE=header\nAUTH_HEADER=X-Remote-User\n", encoding="utf-8")  # gone on 06/10/2026 as well
    assert load_settings({}, old).auth_mode == "choose"


@pytest.mark.exigence("EX-039")
def test_an_unknown_sign_in_mode_is_refused(tmp_path):
    with pytest.raises(ValueError):
        load_settings({"AUTH_MODE": "magic"}, tmp_path / "none.env")


@pytest.mark.exigence("EX-039")
def test_a_fixed_date_makes_the_demonstration_reproducible(tmp_path):
    assert load_settings({"APP_TODAY": "2026-10-12"}, tmp_path / "none.env").today.isoformat() == "2026-10-12"


def test_production_is_named_as_such():
    assert Settings(env="prod").is_production and not Settings().is_production
    assert Settings().secret_key == NO_SECRET


def test_a_kerberos_identity_is_reduced_to_its_login():
    assert identity.normalise_login("DOMAIN\\user1") == "USER1"
    assert identity.normalise_login("user1@REALM") == "USER1"
    assert identity.normalise_login("  user1 ") == "USER1"


def test_the_sign_in_cookie_is_signed_and_expires():
    settings = Settings(secret_key="a-key", session_hours=1)
    cookie = identity.session_value(settings, "user1")
    assert identity.login_from_session(settings, cookie) == "USER1"
    with pytest.raises(identity.AuthenticationError):
        identity.login_from_session(settings, cookie, now=time.time() + 7200)
    with pytest.raises(identity.AuthenticationError):
        identity.login_from_session(Settings(secret_key="another-key"), cookie)
    for bad in (None, "", "not-a-cookie"):
        with pytest.raises(identity.AuthenticationError):
            identity.login_from_session(settings, bad)


@pytest.mark.exigence("EX-041")
def test_a_password_never_reaches_a_screen_or_the_journal():
    assert "secret" not in hiding.hide("DSN=x;PWD=secret;UID=u")
    assert "secret" not in hiding.hide("postgresql://user:secret@host/db")
    assert "secret" not in hiding.hide("the key is secret", "secret")


@pytest.mark.exigence("EX-041")
def test_the_technical_journal_writes_where_the_settings_say(tmp_path):
    settings = Settings(data_dir=str(tmp_path))
    logs.setup(settings)
    assert logs.file_of(settings).parent.name == "logs"
    log = logging.getLogger("ito_production_service_management.test")
    mark = logs.failed(log, "something happened", ValueError("with a password PWD=secret"))
    assert len(mark) == 6
    written = "\n".join(line.text for line in logs.read(settings, only_errors=True))
    assert "secret" not in written
