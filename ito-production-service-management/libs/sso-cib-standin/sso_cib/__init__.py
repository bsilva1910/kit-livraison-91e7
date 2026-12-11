"""Stand-in of sso_cib, the SSO library of the CTO Office of the bank: the development machine has no identity provider.

The names bnp_shared.sso uses, as the README of sso_cib describes them; the provider refuses to start a sign-in.
STANDIN tells bnp_shared.sso (and hc-monitoring check) which one is installed; the real package does not define it.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, Optional

STANDIN = True
NOT_HERE = "sso_cib stand-in: the SSO of the bank is only reachable from the bank"


class OIDCError(Exception):
    pass


class OIDCConfigError(OIDCError):
    pass


class OIDCConfig:
    def __init__(
        self,
        issuer_url: str,
        client_id: str,
        client_secret: str,
        redirect_uri: str,
        scopes: Optional[Iterable[str]] = None,
        use_pkce: bool = True,
        authorization_endpoint: str = "",
        token_endpoint: str = "",
    ) -> None:
        self.issuer_url, self.client_id, self.client_secret = issuer_url, client_id, client_secret
        self.redirect_uri, self.scopes, self.use_pkce = redirect_uri, list(scopes or ()), use_pkce
        self.authorization_endpoint, self.token_endpoint = authorization_endpoint, token_endpoint


class InMemoryUserStore:
    pass


class InMemorySessionStore:
    pass


class StaticQueryParams:
    def __init__(self, values: Dict[str, str]) -> None:
        self.values = dict(values)

    def to_dict(self) -> Dict[str, str]:
        return dict(self.values)

    def clear(self) -> None:
        self.values.clear()


class OidcAuthProvider:
    def __init__(self, config: OIDCConfig, **ports: Any) -> None:
        self.config = config

    def build_auth_url(self) -> str:
        raise OIDCConfigError(NOT_HERE)

    def login(self) -> Any:
        raise OIDCConfigError(NOT_HERE)
