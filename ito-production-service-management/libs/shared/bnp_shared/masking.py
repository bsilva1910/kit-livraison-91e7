"""Taking the passwords out of a text. A driver writes its connection string in its error messages, a library writes an
address with a password in a trace, and both end up on a screen or in the technical journal: anything shown or written
goes through hide() first."""

from __future__ import annotations

import re

# PWD=..., password=..., token=..., with what comes before (DB_POSTGRES_PASSWORD=, client_secret=)
WRITTEN = re.compile(r"(?i)\b(\w*(?:pwd|password|secret|secret_key|token))\s*=\s*[^;,\s]+")
# scheme://user:password@server, a password holding a / included. Bounded, and no colon in the account: the text comes
# from anybody (the address of a request in the journal), and an unbounded pattern took seconds on a long one (02/12/2026)
IN_ADDRESS = re.compile(r"://[^/:@\s]{0,256}:[^@\s]{1,512}@")


def hide(text: str, *secrets: str) -> str:
    """The same text with every password taken out, both the ones we know and the ones we recognise by their shape."""
    out = text
    for secret in secrets:
        if secret:
            out = out.replace(secret, "***")
    out = WRITTEN.sub(r"\1=***", out)
    return IN_ADDRESS.sub("://***@", out)
