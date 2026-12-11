"""Reading and storing files in an S3 bucket (an internal S3 service, or any S3-compatible store), with
boto3, the same on the workstation and the server.

The application describes the bucket once (Bucket: the address of the service, the bucket, the access key and its
secret, the certificate authorities of the company when its certificates are its own) and calls files(), read(), write(), upload(),
download(). The addresses are written path-style (https://s3.example/bucket/key), which every internal S3 service
accepts, and the checksums that recent boto3 adds by default are only sent when the service requires them (older
S3-compatible stores refuse them). The secret never appears in an error, nor in the repr of a Bucket.

    bucket = s3.Bucket(endpoint="https://s3.example.com", name="exports", access_key=key, secret_key=secret)
    s3.write(bucket, "exports/2026-10-22/vendors.csv", data, target="Exports")
    names = [f.key for f in s3.files(bucket, "exports/", target="Exports")]
"""

from __future__ import annotations

import importlib
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

from bnp_shared import calls, interfaces
from bnp_shared.masking import hide

TIMEOUT = 60  # seconds to reach the service and between two pieces of an answer
MISSING = ("NoSuchKey", "404", "NotFound")
REFUSED = ("AccessDenied", "403", "InvalidAccessKeyId", "SignatureDoesNotMatch", "InvalidToken")


class S3Error(interfaces.StoreError):
    """The bucket could not be read or written: service, rights or name. The message never holds the secret."""


class S3NotFound(S3Error, interfaces.NotFound):
    """No file under this key."""


class DriverMissing(S3Error):
    """boto3 is not installed: the extra s3 of the application was left out."""


@dataclass(frozen=True)
class Bucket:
    """One bucket and how to reach it. endpoint empty: AWS itself (region then says which)."""

    endpoint: str
    name: str
    access_key: str
    secret_key: str = field(repr=False)
    region: str = "us-east-1"  # what most internal services expect when they do not care
    ca_bundle: str = ""  # a file of certificate authorities; empty: those of the machine
    path_style: bool = True  # https://s3.example/bucket/key; False lets boto3 choose (bucket.s3.example/key)
    timeout: int = TIMEOUT


@dataclass(frozen=True)
class StoredFile:
    key: str
    size: int  # bytes
    modified: Optional[datetime]


def _module(name: str) -> Optional[Any]:
    try:
        return importlib.import_module(name)
    except ImportError:
        return None


_CLIENTS: Dict[Bucket, Tuple[Any, Any]] = {}  # bucket -> (the boto3 that made it, its client)
_LOCK = threading.Lock()


def _client(bucket: Bucket) -> Any:
    """The client of this bucket, made once and kept (0.26.0, audit of performance of the shared layer, P3: a client
    made for each call read the model of the service again and opened a new TLS connection). A client of boto3 is
    safe to share between threads."""
    boto3, botocore = _module("boto3"), _module("botocore.config")
    if boto3 is None or botocore is None:
        raise DriverMissing("The S3 library (boto3) is not installed: install the extra s3 of the application.")
    with _LOCK:
        held = _CLIENTS.get(bucket)
        if held is None or held[0] is not boto3:
            held = _CLIENTS[bucket] = (boto3, _new_client(boto3, botocore, bucket))
        return held[1]


def _new_client(boto3: Any, botocore: Any, bucket: Bucket) -> Any:
    options: Dict[str, Any] = {
        "connect_timeout": bucket.timeout,
        "read_timeout": bucket.timeout,
        "retries": {"max_attempts": 3, "mode": "standard"},
        "s3": {"addressing_style": "path" if bucket.path_style else "auto"},
    }
    try:  # boto3 >= 1.36 adds checksums an S3-compatible store may refuse: only when the service requires them
        config = botocore.Config(request_checksum_calculation="when_required", response_checksum_validation="when_required", **options)
    except TypeError:  # an older boto3 sends none anyway
        config = botocore.Config(**options)
    return boto3.client(
        "s3",
        endpoint_url=bucket.endpoint or None,
        aws_access_key_id=bucket.access_key,
        aws_secret_access_key=bucket.secret_key,
        region_name=bucket.region or None,
        verify=bucket.ca_bundle or True,
        config=config,
    )


def _code(exc: Exception) -> str:
    response = getattr(exc, "response", None)
    return str(response.get("Error", {}).get("Code", "")) if isinstance(response, dict) else ""


def _failed(exc: Exception, bucket: Bucket, key: str) -> S3Error:
    """The error of boto3 said in our words, without the secret."""
    code, detail = _code(exc), hide(str(exc), bucket.secret_key)
    if code in MISSING:
        return S3NotFound("No file %s in the bucket %s." % (key, bucket.name))
    if code == "NoSuchBucket":
        return S3Error("The bucket %s does not exist on %s." % (bucket.name, bucket.endpoint or "AWS"))
    if code in REFUSED:
        return S3Error("S3 refused the access to %s (key or rights): %s" % (bucket.name, detail))
    return S3Error("S3 not reachable or not usable: %s" % detail)


def _call(bucket: Bucket, key: str, run: Any) -> Any:
    try:
        return run(_client(bucket))
    except S3Error:
        raise
    except Exception as exc:  # noqa: BLE001  (network, TLS, rights, name: all said the same way)
        raise _failed(exc, bucket, key) from exc


def files(bucket: Bucket, prefix: str = "", target: str = "S3", deep: bool = True) -> List[StoredFile]:
    """Every file whose key starts with prefix, in the order of the keys; deep False: only those right under it, as in a
    folder (prefix ending with /). The call is recorded by the monitoring under target, a label chosen by the
    application (never an address or a key)."""

    def run(client: Any) -> List[StoredFile]:
        found: List[StoredFile] = []
        options = {} if deep else {"Delimiter": "/"}
        for page in client.get_paginator("list_objects_v2").paginate(Bucket=bucket.name, Prefix=prefix, **options):
            found += [StoredFile(item["Key"], int(item.get("Size", 0)), item.get("LastModified")) for item in page.get("Contents", [])]
        return found

    with calls.watch("s3", target) as call:
        found: List[StoredFile] = _call(bucket, prefix, run)
        call.rows = len(found)
    return found


def read(bucket: Bucket, key: str, target: str = "S3") -> bytes:
    """The content of one file; S3NotFound when there is none under this key."""
    with calls.watch("s3", target):
        data: bytes = _call(bucket, key, lambda client: client.get_object(Bucket=bucket.name, Key=key)["Body"].read())
    return data


def write(bucket: Bucket, key: str, data: bytes, target: str = "S3", content_type: str = "") -> None:
    """Stores data under key, replacing the file already there. S3 writes a file whole or not at all."""
    extra = {"ContentType": content_type} if content_type else {}
    with calls.watch("s3", target):
        _call(bucket, key, lambda client: client.put_object(Bucket=bucket.name, Key=key, Body=data, **extra))


def upload(bucket: Bucket, path: Path, key: str, target: str = "S3") -> None:
    """Stores a file of the machine under key, in pieces when it is large."""
    if not Path(path).is_file():
        raise S3Error("Nothing to upload: %s is not a file." % path)
    with calls.watch("s3", target):
        _call(bucket, key, lambda client: client.upload_file(str(path), bucket.name, key))


def download(bucket: Bucket, key: str, path: Path, target: str = "S3") -> None:
    """Writes the file under key to path on the machine; the folder must exist. S3NotFound when there is none."""
    with calls.watch("s3", target):
        _call(bucket, key, lambda client: client.download_file(bucket.name, key, str(path)))


@dataclass(frozen=True)
class Store:
    """A bucket as an interfaces.FileStore: a folder is a part of the key (exports/2026/a.csv), root the part every
    key of this store starts with, so that several flows can share one bucket."""

    bucket: Bucket
    root: str = ""
    target: str = "S3"

    def files(self, folder: str = "", pattern: str = "*") -> List[interfaces.StoredFile]:
        base = interfaces.join(self.root, folder)
        prefix = base + "/" if base else ""
        found = [
            interfaces.StoredFile(item.key[len(prefix) :], interfaces.join(folder, item.key[len(prefix) :]), item.size, item.modified)
            for item in files(self.bucket, prefix, self.target, deep=False)
        ]
        return sorted(
            (f for f in found if f.name and "/" not in f.name and interfaces.matches(f.name, pattern)), key=lambda f: f.name.lower()
        )

    def read(self, path: str) -> bytes:
        return read(self.bucket, interfaces.join(self.root, path), self.target)

    def write(self, path: str, data: bytes) -> None:
        write(self.bucket, interfaces.join(self.root, path), data, self.target)


def status() -> str:
    """Whether this machine can reach S3, for the diagnostic (never connects)."""
    return "boto3" if _module("boto3") is not None else "no S3 library (extra s3 not installed)"


if TYPE_CHECKING:  # pragma: no cover - mypy proves the interface is kept
    _store: interfaces.FileStore = Store(Bucket("", "", "", ""))
