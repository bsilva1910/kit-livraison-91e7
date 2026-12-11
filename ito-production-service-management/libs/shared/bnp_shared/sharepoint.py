"""Reading and writing files in a document library of SharePoint, of both kinds: SharePoint Online
(Microsoft 365) and SharePoint Server (installed in the company). The application describes the site once and calls the
same files(), read(), write() for both; a path is written from the library, folder/name.

- Online: through Microsoft Graph, as an application registered in Entra ID (tenant, client id, client secret, with
  the right Sites.Selected or Sites.ReadWrite.All granted by the administrators of Microsoft 365). Nothing to install:
  the standard library makes the calls. A large file is sent in pieces.
- Server: through its REST API (/_api/web), signed in as a Windows account (NTLM, DOMAIN\\account), with requests and
  requests-ntlm (the extra sharepoint of the application).

The secret or the password never appears in an error, nor in the repr of a site. Every call is recorded by the
monitoring under target, a label chosen by the application.

    site = sharepoint.Online("https://example.sharepoint.com/sites/finance", tenant_id=t, client_id=c, client_secret=s)
    names = [f.path for f in sharepoint.files(site, "Imports/2026", target="Imports")]
    sharepoint.write(site, "Exports/vendors.xlsx", data, target="Exports")
"""

from __future__ import annotations

import importlib
import json
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Mapping, Optional, Tuple, Union

from bnp_shared import calls, interfaces
from bnp_shared.masking import hide

TIMEOUT = 60  # seconds to reach SharePoint and between two pieces of an answer
GRAPH = "https://graph.microsoft.com"
LOGIN = "https://login.microsoftonline.com/%s/oauth2/v2.0/token"
SMALL = 4 * 1024 * 1024  # Graph takes a file up to 4 MB in one call; above, an upload session
PIECE = 16 * 320 * 1024  # 5 MB, a multiple of 320 KB as Graph requires
SERVER_LIBRARY = "Shared Documents"  # the default library of a site of SharePoint Server, in its address
VERBOSE = "application/json;odata=verbose"  # understood by every SharePoint Server since 2013


class SharePointError(interfaces.StoreError):
    """SharePoint could not be read or written: network, rights, site, library. Never holds a secret."""


class SharePointNotFound(SharePointError, interfaces.NotFound):
    """No file or folder at this path, or no such site or library."""


class DriverMissing(SharePointError):
    """requests-ntlm is not installed (SharePoint Server only): the extra sharepoint of the application was left out."""


@dataclass(frozen=True)
class Online:
    """A site of SharePoint Online, reached by Microsoft Graph as a registered application."""

    site: str  # https://<tenant>.sharepoint.com/sites/<name>
    tenant_id: str
    client_id: str
    client_secret: str = field(repr=False)
    library: str = ""  # its name or the last part of its address; empty: the default library of the site
    ca_bundle: str = ""  # a file of certificate authorities (a proxy that reads TLS); empty: those of the machine
    timeout: int = TIMEOUT


@dataclass(frozen=True)
class Server:
    """A site of SharePoint Server, installed in the company, reached with a Windows account."""

    site: str  # https://<sharepoint server>/sites/<name>
    user: str  # DOMAIN\\account
    password: str = field(repr=False)
    library: str = SERVER_LIBRARY  # as in its address (Shared Documents, Documents partages...)
    ca_bundle: str = ""
    timeout: int = TIMEOUT


Site = Union[Online, Server]


SharedFile = interfaces.StoredFile  # path from the library: folder/name, what read() and write() take


def _module(name: str) -> Optional[Any]:
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


def _clean(path: str) -> str:
    """folder/name, whatever slashes the application wrote."""
    return "/".join(part for part in path.replace("\\", "/").split("/") if part)


def _parent(path: str) -> Tuple[str, str]:
    folder, _, name = _clean(path).rpartition("/")
    if not name:
        raise SharePointError("A file path is needed (folder/name), not '%s'." % path)
    return folder, name


def _when(text: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(text))
    except ValueError:
        return None


def _json(data: bytes) -> Dict[str, Any]:
    try:
        found = json.loads(data.decode("utf-8")) if data else {}
    except ValueError:
        return {}
    return found if isinstance(found, dict) else {}


def _reason(answer: Dict[str, Any]) -> str:
    """The message of an error of Graph ({error: {message}}), of SharePoint Server ({error: {message: {value}}}) or of
    the sign-in ({error, error_description})."""
    error = answer.get("error")
    if isinstance(error, dict):
        message = error.get("message")
        return str(message.get("value", "") if isinstance(message, dict) else message or error.get("code", ""))
    return str(answer.get("error_description") or error or "")


def _check(code: int, data: bytes, what: str) -> None:
    if code < 400:
        return
    reason = _reason(_json(data))[:300]
    if code == 404:
        raise SharePointNotFound("Not found on SharePoint: %s." % what)
    if code in (401, 403):
        raise SharePointError("SharePoint refused the access to %s (account or rights): %s" % (what, reason or code))
    raise SharePointError("SharePoint answered %d for %s: %s" % (code, what, reason or "no detail"))


# SharePoint Online, through Microsoft Graph ------------------------------------------------------------------------

_TOKENS: Dict[Tuple[str, str], Tuple[str, float]] = {}  # (tenant, client) -> token, valid until
# 0.26.0 (audit of performance of the shared layer, P2): what does not change from one call to the next is kept, so
# that a file costs one call to Graph and its download, no longer four calls each with its own TLS set-up
DRIVE_SECONDS = 3600  # how long the id of a library is kept before it is looked for again
_DRIVES: Dict[Tuple[str, str, str, str], Tuple[str, float]] = {}  # (site, library, tenant, client) -> id, until
_CONTEXTS: Dict[str, ssl.SSLContext] = {}  # ca_bundle -> the TLS context made from it (safe to share between threads)
_LOCK = threading.Lock()
_LOCAL = threading.local()  # the sessions of SharePoint Server of this thread (NTLM signs in a connection, not a call)


def forget() -> None:
    """Forget what is kept between calls (tokens, libraries, TLS contexts, the sessions of this thread): the tests, a
    secret changed while the application runs."""
    with _LOCK:
        _TOKENS.clear()
        _DRIVES.clear()
        _CONTEXTS.clear()
    _LOCAL.sessions = {}


def _context(ca_bundle: str) -> ssl.SSLContext:
    """The TLS context of these certificate authorities, made once: reading them costs about 10 ms each time."""
    with _LOCK:
        found = _CONTEXTS.get(ca_bundle)
        if found is None:
            found = _CONTEXTS[ca_bundle] = ssl.create_default_context(cafile=ca_bundle or None)
        return found


def _http(method: str, url: str, headers: Mapping[str, str], body: Optional[bytes], site: Online) -> Tuple[int, bytes]:
    """One call to Microsoft 365: its code and its body, an error answer included (the network failing raises)."""
    if not url.startswith("https://"):
        raise SharePointError("SharePoint Online is reached in https only.")
    request = urllib.request.Request(url, data=body, method=method, headers=dict(headers))  # noqa: S310
    context = _context(site.ca_bundle)
    try:
        with urllib.request.urlopen(request, timeout=site.timeout, context=context) as answer:  # noqa: S310 (https)
            return int(answer.status), bytes(answer.read())
    except urllib.error.HTTPError as exc:
        return int(exc.code), bytes(exc.read())


def _token(site: Online) -> str:
    key = (site.tenant_id, site.client_id)
    held = _TOKENS.get(key)
    if held is not None and held[1] > time.time():
        return held[0]
    body = urllib.parse.urlencode(
        {"grant_type": "client_credentials", "client_id": site.client_id, "client_secret": site.client_secret, "scope": GRAPH + "/.default"}
    ).encode()
    code, data = _http(
        "POST", LOGIN % urllib.parse.quote(site.tenant_id, safe=""), {"Content-Type": "application/x-www-form-urlencoded"}, body, site
    )
    answer = _json(data)
    if code >= 400 or "access_token" not in answer:
        raise SharePointError("Microsoft 365 refused the application %s: %s" % (site.client_id, _reason(answer)[:300] or code))
    _TOKENS[key] = (str(answer["access_token"]), time.time() + int(answer.get("expires_in", 3600)) - 120)
    return str(answer["access_token"])


def _graph(site: Online, method: str, path: str, what: str, body: Optional[bytes] = None, kind: str = "application/json") -> Dict[str, Any]:
    url = path if path.startswith("https://") else GRAPH + "/v1.0" + path
    headers = {"Authorization": "Bearer " + _token(site), "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = kind
    code, data = _http(method, url, headers, body, site)
    _check(code, data, what)
    return _json(data)


def _drive(site: Online) -> str:
    """The id of the library, found from the address of the site, then kept DRIVE_SECONDS."""
    key = (site.site, site.library, site.tenant_id, site.client_id)
    held = _DRIVES.get(key)
    if held is not None and held[1] > time.time():
        return held[0]
    found = _find_drive(site)
    _DRIVES[key] = (found, time.time() + DRIVE_SECONDS)
    return found


def _forget_drive(site: Online) -> None:
    """A file not found: the library may have moved; it is looked for again at the next call."""
    _DRIVES.pop((site.site, site.library, site.tenant_id, site.client_id), None)


def _find_drive(site: Online) -> str:
    parts = urllib.parse.urlsplit(site.site)
    where = (
        "/sites/%s:%s" % (parts.hostname, urllib.parse.quote(parts.path.rstrip("/")))
        if parts.path.strip("/")
        else "/sites/%s" % parts.hostname
    )
    found = _graph(site, "GET", where, "the site %s" % site.site)
    site_id = urllib.parse.quote(str(found.get("id", "")), safe=",")
    if not site.library:
        return str(_graph(site, "GET", "/sites/%s/drive" % site_id, "the library of %s" % site.site)["id"])
    drives = _graph(site, "GET", "/sites/%s/drives" % site_id, "the libraries of %s" % site.site).get("value", [])
    for drive in drives:
        address = urllib.parse.unquote(urllib.parse.urlsplit(str(drive.get("webUrl", ""))).path.rstrip("/"))
        if site.library in (drive.get("name"), address.rsplit("/", 1)[-1]):
            return str(drive["id"])
    raise SharePointNotFound(
        "No library %s on %s (there are: %s)." % (site.library, site.site, ", ".join(str(d.get("name")) for d in drives) or "none")
    )


def _item(drive: str, path: str, then: str = "") -> str:
    """The address of an item of the library by its path (root:/a/b.xlsx:/content), the root when path is empty."""
    clean = _clean(path)
    if not clean:
        return "/drives/%s/root%s" % (drive, "/" + then if then else "")
    return "/drives/%s/root:/%s%s" % (drive, urllib.parse.quote(clean), ":/" + then if then else "")


def _online_files(site: Online, folder: str) -> List[SharedFile]:
    drive, found = _drive(site), []
    page = _graph(site, "GET", _item(drive, folder, "children"), "the folder '%s'" % _clean(folder))
    while True:
        found += [
            SharedFile(
                str(item["name"]),
                "/".join(p for p in (_clean(folder), str(item["name"])) if p),
                int(item.get("size", 0)),
                _when(item.get("lastModifiedDateTime")),
            )
            for item in page.get("value", [])
            if "file" in item
        ]
        following = page.get("@odata.nextLink")
        if not following:
            return found
        page = _graph(site, "GET", str(following), "the folder '%s'" % _clean(folder))


def _online_read(site: Online, path: str) -> bytes:
    try:
        item = _graph(site, "GET", _item(_drive(site), path), "the file '%s'" % _clean(path))
    except SharePointNotFound:
        _forget_drive(site)
        raise
    link = item.get("@microsoft.graph.downloadUrl")
    if not link:
        raise SharePointError("'%s' is a folder, not a file." % _clean(path))
    code, data = _http("GET", str(link), {}, None, site)  # a link signed for this download: no token with it
    _check(code, data, "the file '%s'" % _clean(path))
    return data


def _online_write(site: Online, path: str, data: bytes) -> None:
    _parent(path)
    drive, what = _drive(site), "the file '%s'" % _clean(path)
    if len(data) <= SMALL:
        _graph(site, "PUT", _item(drive, path, "content"), what, data, "application/octet-stream")
        return
    plan = json.dumps({"item": {"@microsoft.graph.conflictBehavior": "replace"}}).encode()
    upload = str(_graph(site, "POST", _item(drive, path, "createUploadSession"), what, plan).get("uploadUrl", ""))
    for start in range(0, len(data), PIECE):
        piece = data[start : start + PIECE]
        code, answer = _http("PUT", upload, {"Content-Range": "bytes %d-%d/%d" % (start, start + len(piece) - 1, len(data))}, piece, site)
        _check(code, answer, what)


# SharePoint Server, through its REST API ---------------------------------------------------------------------------


def _session(site: Server) -> Any:
    requests, ntlm = _module("requests"), _module("requests_ntlm")
    if requests is None or ntlm is None:
        raise DriverMissing(
            "SharePoint Server needs requests-ntlm, which is not installed: install the extra sharepoint of the application."
        )
    sessions: Dict[Tuple[str, str, str, str], Any] = getattr(_LOCAL, "sessions", None) or {}
    _LOCAL.sessions = sessions
    key = (site.site, site.user, site.password, site.ca_bundle)
    session = sessions.get(key)
    if session is None:  # kept for the next calls of this thread: its connections stay signed in (0.26.0)
        session = requests.Session()
        session.auth = ntlm.HttpNtlmAuth(site.user, site.password)
        session.verify = site.ca_bundle or True
        session.headers.update({"Accept": VERBOSE})
        sessions[key] = session
    return session


def _relative(site: Server, path: str) -> str:
    """The address of a file or folder from the root of the server (/sites/x/Shared Documents/folder/name)."""
    base = urllib.parse.urlsplit(site.site).path.rstrip("/")
    return base + "/" + "/".join(p for p in (_clean(site.library), _clean(path)) if p)


def _literal(text: str) -> str:
    """A text inside '...' in an address of the REST API."""
    return urllib.parse.quote(text.replace("'", "''"), safe="/")


def _server(site: Server, method: str, call: str, what: str, **options: Any) -> Any:
    if not site.site.startswith(("https://", "http://")):
        raise SharePointError("The address of a SharePoint site starts with https://.")
    answer = _session(site).request(method, site.site.rstrip("/") + "/_api/" + call, timeout=site.timeout, **options)
    _check(int(answer.status_code), bytes(answer.content), what)
    return answer


def _server_files(site: Server, folder: str) -> List[SharedFile]:
    call = "web/GetFolderByServerRelativeUrl('%s')/Files" % _literal(_relative(site, folder))
    items = _json(bytes(_server(site, "GET", call, "the folder '%s'" % _clean(folder)).content))
    return [
        SharedFile(
            str(item["Name"]),
            "/".join(p for p in (_clean(folder), str(item["Name"])) if p),
            int(item.get("Length") or 0),
            _when(item.get("TimeLastModified")),
        )
        for item in items.get("d", {}).get("results", [])
    ]


def _server_read(site: Server, path: str) -> bytes:
    call = "web/GetFileByServerRelativeUrl('%s')/$value" % _literal(_relative(site, path))
    return bytes(_server(site, "GET", call, "the file '%s'" % _clean(path)).content)


def _server_write(site: Server, path: str, data: bytes) -> None:
    folder, name = _parent(path)
    what = "the file '%s'" % _clean(path)
    digest = _json(bytes(_server(site, "POST", "contextinfo", "the site %s" % site.site).content))
    token = digest.get("d", {}).get("GetContextWebInformation", {}).get("FormDigestValue", "")
    call = "web/GetFolderByServerRelativeUrl('%s')/Files/add(url='%s',overwrite=true)" % (_literal(_relative(site, folder)), _literal(name))
    _server(site, "POST", call, what, data=data, headers={"X-RequestDigest": token, "Content-Type": "application/octet-stream"})


# The same calls for both --------------------------------------------------------------------------------------------


def _guard[T](site: Site, run: Callable[[], T]) -> T:
    secret = site.client_secret if isinstance(site, Online) else site.password
    try:
        return run()
    except SharePointError as exc:
        if secret and secret in str(exc):
            raise type(exc)(hide(str(exc), secret)) from None
        raise
    except Exception as exc:  # noqa: BLE001  (network, TLS, proxy: all said the same way)
        raise SharePointError("SharePoint not reachable: %s" % hide(str(exc), secret)[:300]) from exc


def files(site: Site, folder: str = "", target: str = "SharePoint") -> List[SharedFile]:
    """The files of one folder of the library (its sub-folders are not entered); folder empty: the top of it."""
    with calls.watch("sharepoint", target) as call:
        found = _guard(site, lambda: _online_files(site, folder) if isinstance(site, Online) else _server_files(site, folder))
        call.rows = len(found)
    return found


def read(site: Site, path: str, target: str = "SharePoint") -> bytes:
    """The content of one file (folder/name); SharePointNotFound when there is none."""
    with calls.watch("sharepoint", target):
        return _guard(site, lambda: _online_read(site, path) if isinstance(site, Online) else _server_read(site, path))


def write(site: Site, path: str, data: bytes, target: str = "SharePoint") -> None:
    """Stores data at folder/name, replacing the file already there. On SharePoint Server, the folder must exist."""
    with calls.watch("sharepoint", target):
        _guard(site, lambda: _online_write(site, path, data) if isinstance(site, Online) else _server_write(site, path, data))


@dataclass(frozen=True)
class Store:
    """A library as an interfaces.FileStore; root, a folder of the library every path of this store starts from."""

    site: Site
    root: str = ""
    target: str = "SharePoint"

    def files(self, folder: str = "", pattern: str = "*") -> List[interfaces.StoredFile]:
        found = files(self.site, interfaces.join(self.root, folder), self.target)
        return sorted(
            (
                interfaces.StoredFile(f.name, interfaces.join(folder, f.name), f.size, f.modified)
                for f in found
                if interfaces.matches(f.name, pattern)
            ),
            key=lambda f: f.name.lower(),
        )

    def read(self, path: str) -> bytes:
        return read(self.site, interfaces.join(self.root, path), self.target)

    def write(self, path: str, data: bytes) -> None:
        write(self.site, interfaces.join(self.root, path), data, self.target)


def status() -> str:
    """What this machine can reach, for the diagnostic (never connects)."""
    server = (
        "requests-ntlm"
        if _module("requests_ntlm") is not None and _module("requests") is not None
        else "no requests-ntlm (extra sharepoint not installed)"
    )
    return "Online: standard library; Server: %s" % server


if TYPE_CHECKING:  # pragma: no cover - mypy proves the interface is kept
    _store: interfaces.FileStore = Store(Server("", "", ""))
