#!/usr/bin/env python3
"""Livraison sur le poste : le zip d'un depot public GitHub, fait par caravelio/tools/depot-public.py (30/10/2026).

Records the delivery in tools/delivery/history/ and gives what that zip holds (collect(), is_text(), placeholders()).
Also builds PowerShell scripts (Windows PowerShell 5.1 compatible) that contain the repository compressed in a ZIP kept in
memory and converted to base64 text, and a page that shows them with "Copy" buttons, both in tools/delivery/out/: nothing
is published any more.

    python tools/delivery/build_delivery.py            # build (no new delivery number if nothing changed)
    python tools/delivery/build_delivery.py --record   # build and record the delivery in tools/delivery/history/

What the script does on the workstation: see tools/delivery/installer.ps1 (inserted in the last block).
"""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import html
import io
import json
import os
import re
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
HISTORY = HERE / "history"
OUT = HERE / "out"
DEFAULT_PAGE = OUT / "index.html"  # never published since 30/10/2026 (the caravelio page is gone)
# the bank logo is never in this repository: put by hand next to the page, it gives a block that drops it in config/branding/
LOGO_FILE = DEFAULT_PAGE.parent / "logo-header.png"
# Le prototype de la specification non plus : pose a la main a cote de la page, il part avec les pages du poste.
PROTO_FILE = DEFAULT_PAGE.parent / "proto" / "index.html"
PAGES_DIR = "ito-production-service-management-pages"  # dossier pose sur le poste, a cote du depot

INCLUDE_ROOTS = ["libs", "apps", "tests", "migrations", "deploy", "tools", "docs", "config"]
INCLUDE_FILES = [
    "pyproject.toml",
    "README.md",
    "CLAUDE.md",
    ".env.example",
    ".gitignore",
    "Makefile",
    "valeurs-bnp.example.psd1",
    "uv.lock",
    "uv.example.toml",
    "Dockerfile",
    ".dockerignore",
    "docker-compose.yaml",
]  # uv.lock : le poste installe les versions qu'il fige
# Partial update from the previous delivery shown first (local test working at the bank since 22/09/2026).
WITH_UPDATES = True
CATCH_UP = 5  # a missed delivery: updates also offered from the deliveries before the previous one (collapsed on the page)
# The Dockerfile of the server (root, deploy/docker/) is delivered; docker/ only serves the NAS demonstration.
EXCLUDED_PARTS = {
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".venv",
    ".venv39",
    "history",
    "out",
    "node_modules",
    ".claude",
    ".llm-backup",
}
EXCLUDED_SUFFIXES = {".pyc", ".db", ".db-wal", ".db-shm", ".eml", ".log"}
# Local to the bank workstation, never delivered (the installer never writes there either): column mappings produced by
# the bank's language model, and the bank's logo. Only their README travels.
BRAND_DIR = "config/branding"
LOCAL_ONLY = (BRAND_DIR + "/",)
EXCLUDED_NAMES = {"uv.toml", ".env", ".DS_Store", ".coverage", "valeurs-bnp.psd1", "types.json"}
TEXT_SUFFIXES = {
    ".py",
    ".toml",
    ".ini",
    ".md",
    ".txt",
    ".html",
    ".css",
    ".js",
    ".json",
    ".svg",
    ".mako",
    ".example",
    ".psd1",
    ".ps1",
    ".sh",
    ".service",
    ".timer",
    ".conf",
    ".yml",
    ".yaml",
    ".cfg",
    ".j2",
    ".sql",
    ".lock",
    "",
}
PLACEHOLDER = re.compile(r"__([A-Z][A-Z0-9_]+)__")
LINE = 100
DEFAULT_CHUNK_CHARS = 240_000


def collect(root: Optional[Path] = None) -> Dict[str, bytes]:
    """Files of the delivery (repo-relative path with '/', text normalised to LF)."""
    root = root or ROOT
    files: Dict[str, bytes] = {}
    candidates: List[Path] = [root / name for name in INCLUDE_FILES if (root / name).is_file()]
    for top in INCLUDE_ROOTS:
        base = root / top
        if base.is_dir():
            candidates.extend(p for p in base.rglob("*") if p.is_file())
    for path in sorted(candidates):
        rel = path.relative_to(root)
        if set(rel.parts) & EXCLUDED_PARTS or path.name in EXCLUDED_NAMES or path.suffix in EXCLUDED_SUFFIXES:
            continue
        if rel.as_posix().startswith(LOCAL_ONLY) and path.name != "README.md":
            continue
        if rel.parts[0] == "tools" and rel.parts[1:2] == ("delivery",) and path.suffix == ".ps1" and path.name != "installer.ps1":
            continue
        data = path.read_bytes()
        if path.suffix in TEXT_SUFFIXES and b"\0" not in data:
            data = data.replace(b"\r\n", b"\n")
        files[rel.as_posix()] = data
    return files


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


WORKSTATION_ONLY = {"PYPI_MIRROR", "PIP_PROXY"}


def placeholders(files: Dict[str, bytes]) -> List[str]:
    found = set()
    for path, data in files.items():
        if Path(path).suffix in TEXT_SUFFIXES:
            keys = set(PLACEHOLDER.findall(data.decode("utf-8", errors="ignore")))
            # The mirror and proxy of valeurs-bnp.psd1 belong to the workstation of the kit owner (the mirror address carries their
            # token): the installer must never write them into a delivered file, which would then leave in the zip.
            if keys & WORKSTATION_ONLY:
                raise SystemExit(
                    "%s: placeholder %s would receive the workstation token, remove it" % (path, ", ".join(sorted(keys & WORKSTATION_ONLY)))
                )
            found.update(keys)
    return sorted(found)


def is_text(path: str) -> bool:
    return Path(path).suffix in TEXT_SUFFIXES or Path(path).name in ("Jenkinsfile")


def build_zip(files: Dict[str, bytes], manifest: dict) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        stamp = (2026, 1, 1, 0, 0, 0)  # fixed date: same content, same payload
        for path in sorted(files):
            info = zipfile.ZipInfo(path, stamp)
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, files[path])
        info = zipfile.ZipInfo(".iaprojecthub/manifest.json", stamp)
        info.compress_type = zipfile.ZIP_DEFLATED
        archive.writestr(info, json.dumps(manifest, indent=1, sort_keys=True))
    return buffer.getvalue()


# Zip du serveur pose a cote de la page (le responsable du kit, 06/10/2026 : que l'integrateur le telecharge depuis son poste), seulement avec
# --server-zip depuis le 07/10/2026 (le responsable du kit : « zip a la demande, pas systematique ») ; sans, les anciens sont retires
# et la page renvoie a zip-livraison.ps1. Meme contenu
# que tools/local/zip-livraison.ps1, moins les valeurs de la banque (deploiement-bnp.psd1), qui ne vont jamais sur le
# site : ces lignes restent vides et se reprennent de l'ancien zip deja deploye. uv.lock n'y est pas, comme dans
# zip-livraison.ps1 : le serveur le recalcule depuis l'Artifactory.
SERVER_ZIP_EXCLUDED = {"uv.lock"}
ZIP_ROOT = "deploy/zip/"  # what the integrator reads (the reset instructions), put at the root of the zip, as zip-livraison.ps1 does
BANK_LINES = [
    ("Dockerfile", "ARG PYTHON_IMAGE=", "image Python de l'Artifactory"),
    ("Dockerfile", "ARG UV_IMAGE=", "image uv de l'Artifactory"),
    ("Dockerfile", 'ARG UV_INSECURE_HOST=""', "hôte de l'Artifactory"),
    ("Dockerfile", 'ARG UV_INDEX=""', "dépôts PyPI de l'Artifactory"),
    ("docker-compose.yaml", "container_name: ito-production-service-management", "suffixe du conteneur"),
    (
        "docker-compose.yaml",
        "image: ito-production-service-management:${ITO_PRODUCTION_SERVICE_MANAGEMENT_VERSION:-0.0.1}",
        "registre de l'image, devant ito-production-service-management:",
    ),
    ("docker-compose.yaml", '- "8809:8000"', "port de déploiement"),
]


def server_zip(files: Dict[str, bytes], delivery: int, label: str, logo: Optional[Path] = None) -> bytes:
    """The zip the integrator deploys, in a ito-production-service-management/ folder, without the bank's values (see BANK_LINES)."""
    for name, line, _ in BANK_LINES:
        if line not in files[name].decode("utf-8"):
            raise SystemExit("%s: the line %s is missing, the server zip would not say what to copy back" % (name, line))
    content = {(p[len(ZIP_ROOT) :] if p.startswith(ZIP_ROOT) else p): d for p, d in files.items() if p not in SERVER_ZIP_EXCLUDED}
    # le logo de la maison est deja sur la page (bloc Logo) ; le .gitignore du zip le laisse suivre le code, comme
    # zip-livraison.ps1 (une chaine qui passe le zip par git le perdait)
    logo = logo or LOGO_FILE
    if logo.is_file():
        content["%s/logo%s" % (BRAND_DIR, logo.suffix)] = logo.read_bytes()
    content[".gitignore"] = b"\n".join(
        line for line in content[".gitignore"].split(b"\n") if b"config/branding" not in line and not line.startswith(b"# logo")
    )
    content[".iaprojecthub/state.json"] = json.dumps({"delivery": delivery, "date": label}).encode("utf-8")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(content):
            info = zipfile.ZipInfo("ito-production-service-management/" + path, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            archive.writestr(info, content[path])
    return buffer.getvalue()


def write_server_zip(page: Path, files: Dict[str, bytes], delivery: int, label: str, wanted: bool = True) -> Optional[Tuple[str, int]]:
    """Writes ito-production-service-management-L<n>.zip next to the page (the previous ones removed) and returns its name and size; not wanted, only
    removes the previous ones, which would no longer match the page."""
    name = "ito-production-service-management-L%d.zip" % delivery if wanted else ""
    page.parent.mkdir(parents=True, exist_ok=True)
    for old in page.parent.glob("ito-production-service-management-L*.zip"):
        if old.name != name:
            old.unlink()
    if not wanted:
        return None
    data = server_zip(files, delivery, label)
    (page.parent / name).write_bytes(data)
    return name, len(data)


def server_zip_html(name: str, size: int) -> str:
    rows = "".join(
        '<tr><td><code class="inline">%s</code></td><td><code class="inline">%s</code></td><td>%s</td></tr>'
        % (html.escape(f), html.escape(line), html.escape(what))
        for f, line, what in BANK_LINES
    )
    return (
        '<p><a class="dl" href="%s" download>Télécharger %s</a> <span class="muted">%d Ko</span></p>'
        '<p>Le zip pour l\'intégrateur, tel que <code class="inline">tools\\local\\zip-livraison.ps1</code> le fait sur le poste, '
        "sans les valeurs de la banque, qui ne vont jamais sur ce site. Avant de l'envoyer, reprendre ces lignes "
        "de l'ancien zip déjà déployé (même fichier, même ligne) :</p>"
        "<table>%s</table>"
        "<p class=\"muted\">Laissées vides, la construction s'arrête avec un message (dépôts de l'Artifactory absents). "
        'Si le poste refuse le téléchargement : <code class="inline">zip-livraison.ps1</code>, comme avant.</p>'
        % (html.escape(name), html.escape(name), round(size / 1024), rows)
    )


def history() -> List[dict]:
    if not HISTORY.is_dir():
        return []
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(HISTORY.glob("*.json"))]


def notes_of(delivery: int) -> Tuple[str, List[str], List[str]]:
    """Business notes of a delivery (tools/delivery/notes/CHANGELOG_v_NNNN.txt): title, then "- " what changes, "> " what to test."""
    path = ROOT / "tools" / "delivery" / "notes" / ("CHANGELOG_v_%04d.txt" % delivery)
    if not path.is_file():
        return "", [], []
    lines = [line.rstrip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    title = lines[0] if lines and not lines[0].startswith(("- ", "> ")) else ""
    return (title, [line[2:] for line in lines if line.startswith("- ")], [line[2:] for line in lines if line.startswith("> ")])


def notes_html(delivery: int, label: str, past: List[dict]) -> Tuple[str, str]:
    """(what changes in this delivery and what to test, journal of all the deliveries newest first)."""
    title, changes, checks = notes_of(delivery)
    current = ""
    if title or changes:
        current = (
            '<details class="step"><summary>Ce qui change dans la livraison %d</summary>'
            "<p><strong>%s</strong></p><ul>%s</ul>%s</details>"
            % (
                delivery,
                html.escape(title),
                "".join("<li>%s</li>" % html.escape(c) for c in changes),
                ("<p><strong>À tester</strong></p><ul>%s</ul>" % "".join("<li>%s</li>" % html.escape(c) for c in checks)) if checks else "",
            )
        )
    dates = {entry["delivery"]: entry["date"] for entry in past}
    dates.setdefault(delivery, label)
    items = []
    for number in sorted(dates, reverse=True):
        t, ch, _ = notes_of(number)
        items.append(
            '<li><strong>Livraison %d</strong> <span class="muted">(%s)</span> %s<ul>%s</ul></li>'
            % (number, html.escape(dates[number]), html.escape(t), "".join("<li>%s</li>" % html.escape(c) for c in ch))
        )
    return current, '<ul class="journal">%s</ul>' % "".join(items)


def set_paths(root: Optional[Path], history_dir: Optional[Path], out_dir: Optional[Path]) -> None:
    """Test hooks: build from another copy of the repository, keep history and scripts elsewhere."""
    global ROOT, HISTORY, OUT
    ROOT = root or ROOT
    HISTORY = history_dir or HISTORY
    OUT = out_dir or OUT


def ps_here_string(name: str, text: str) -> str:
    return "$%s = @'\n%s\n'@" % (name, text)


def split_lines(text: str) -> List[str]:
    return [text[i : i + LINE] for i in range(0, len(text), LINE)]


def scripts_for(payload_b64: str, delivery: int, base: Optional[int], label: str, chunk_chars: int) -> List[str]:
    """One or several blocks to paste in order; the last one checks, unpacks and installs."""
    installer = (HERE / "installer.ps1").read_text(encoding="utf-8")
    lines = split_lines(payload_b64)
    per_chunk = max(1, chunk_chars // (LINE + 1))
    chunks = ["\n".join(lines[i : i + per_chunk]) for i in range(0, len(lines), per_chunk)] or [""]
    total = len(chunks)
    kind = "update" if base is not None else "full"
    tag = "ito-production-service-management-%d-%s" % (delivery, kind)
    header = (
        "# ito-production-service-management - livraison %d (%s) - %s\n"
        "# Coller dans Windows PowerShell (pas en administrateur) puis Entree. Destination par defaut : C:\\Users\\<toi>\\ito-production-service-management\n"
        "# (pour une autre destination, taper d'abord : $Target = 'C:\\chemin\\ito-production-service-management')\n"
        % (delivery, label, kind)
    )
    blocks = []
    for index, chunk in enumerate(chunks, start=1):
        common = (
            "$ErrorActionPreference = 'Stop'\n"
            "$SnowTmp = Join-Path ([IO.Path]::GetTempPath()) '%s'\n"
            "New-Item -ItemType Directory -Force -Path $SnowTmp | Out-Null\n"
            "%s\n"
            "[IO.File]::WriteAllText((Join-Path $SnowTmp 'part%d.txt'), $SnowChunk)\n" % (tag, ps_here_string("SnowChunk", chunk), index)
        )
        if index < total:
            blocks.append(
                "%s# Bloc %d sur %d\n%sWrite-Host 'Bloc %d sur %d enregistre. Colle maintenant le bloc %d.' -ForegroundColor Green\n"
                % (header, index, total, common, index, total, index + 1)
            )
        else:
            settings = "$SnowDelivery = %d\n$SnowBase = %s\n$SnowParts = %d\n$SnowPayloadSha = '%s'\n" % (
                delivery,
                "$null" if base is None else str(base),
                total,
                sha256(payload_b64.encode("ascii")),
            )
            blocks.append("%s# Bloc %d sur %d (installation)\n%s%s%s" % (header, index, total, common, settings, installer))
    return blocks


VERSION_LINE = re.compile(rb'^version = "[^"]*"', re.M)


MAJORS = HERE / "majeures.json"


def version_of(delivery: int, majors: Optional[Dict[str, int]] = None) -> str:
    """The version of the application carries its delivery number (the integrator's request, 12/10/2026): 0.<n>.0. From
    a major version on (the kit owner, 30/11/2026: « repartir de 1.0 quand c'est une majeure, sans casser l'existant »),
    <major>.<n>.0, n counted from the delivery that opened it, written in majeures.json next to this script ({"1": 451}:
    delivery 451 is 1.0.0, 452 is 1.1.0). The hub reads the same file to find the delivery of a release."""
    if majors is None:
        majors = json.loads(MAJORS.read_text(encoding="utf-8")) if MAJORS.is_file() else {}
    opened = [(int(major), int(start)) for major, start in majors.items() if int(start) <= delivery]
    if not opened:
        return "0.%d.0" % delivery
    major, start = max(opened)
    return "%d.%d.0" % (major, delivery - start)


def with_version(files: Dict[str, bytes], delivery: int) -> Dict[str, bytes]:
    """pyproject.toml, and the entry of the application in uv.lock, carry the version of this delivery."""
    version = version_of(delivery).encode("ascii")
    out = dict(files)
    project = files.get("pyproject.toml")
    if project is None:
        return out
    out["pyproject.toml"] = VERSION_LINE.sub(b'version = "' + version + b'"', project, count=1)
    name = re.search(rb'^name = "([^"]+)"', project, re.M)
    if name and "uv.lock" in files:
        entry = re.compile(rb'(\[\[package\]\]\nname = "' + re.escape(name.group(1)) + rb'"\nversion = ")[^"]*(")')
        out["uv.lock"] = entry.sub(lambda m: m.group(1) + version + m.group(2), files["uv.lock"], count=1)
    return out


def record_version(delivery: int) -> None:
    """The repository takes the version of the recorded delivery, so that the next build finds it unchanged. Only
    when the delivery goes to the repository's own history: a test that records elsewhere never touches it."""
    if HISTORY.resolve() != (ROOT / "tools" / "delivery" / "history").resolve():
        return
    for name in ("pyproject.toml", "uv.lock"):
        path = ROOT / name
        if path.is_file():
            data = path.read_bytes()
            changed = with_version({"pyproject.toml": (ROOT / "pyproject.toml").read_bytes(), name: data}, delivery)[name]
            if changed != data:
                path.write_bytes(changed)


def build(record: bool, page: Path, chunk_chars: int, with_server_zip: bool = False) -> dict:
    files = collect()
    file_hashes = {path: sha256(data) for path, data in files.items()}
    past = history()
    last = past[-1] if past else None
    changed = last is None or last["files"] != file_hashes
    delivery = (last["delivery"] + 1 if changed else last["delivery"]) if last else 1
    label = dt.date.today().strftime("%d/%m/%Y") if changed or last is None else last["date"]
    files = with_version(files, delivery)
    file_hashes = {path: sha256(data) for path, data in files.items()}
    text_files = sorted(p for p in files if is_text(p))
    manifest = {
        "delivery": delivery,
        "date": label,
        "files": file_hashes,
        "text_files": text_files,
        "placeholders": placeholders(files),
        "base": None,
    }

    full_b64 = __import__("base64").b64encode(build_zip(files, manifest)).decode("ascii")
    full_blocks = scripts_for(full_b64, delivery, None, label, chunk_chars)

    def update_from(base_entry: dict) -> dict:
        diff = {p: d for p, d in files.items() if base_entry["files"].get(p) != file_hashes[p]}
        upd_manifest = dict(manifest, base=base_entry["delivery"])
        update_b64 = __import__("base64").b64encode(build_zip(diff, upd_manifest)).decode("ascii")
        removed = sorted(set(base_entry["files"]) - set(files))
        return {
            "base": base_entry["delivery"],
            "changed": sorted(diff),
            "removed": removed,
            "blocks": scripts_for(update_b64, delivery, base_entry["delivery"], label, chunk_chars),
            "size": len(update_b64),
        }

    # the deliveries a workstation may still have, newest first: the previous one, then the ones it may have missed
    bases = [e for e in reversed(past) if e["delivery"] < delivery][: 1 + CATCH_UP] if WITH_UPDATES else []
    update = update_from(bases[0]) if bases else None
    catch_up = [update_from(e) for e in bases[1:]]

    if record and changed:
        record_version(delivery)
        HISTORY.mkdir(exist_ok=True)
        (HISTORY / ("%04d.json" % delivery)).write_text(
            json.dumps({"delivery": delivery, "date": label, "files": file_hashes}, indent=1, sort_keys=True), encoding="utf-8"
        )
    out = OUT
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.ps1"):
        old.unlink()
    for index, block in enumerate(full_blocks, start=1):
        (out / ("livraison-%d-complete-bloc%d.ps1" % (delivery, index))).write_bytes(block.encode("utf-8"))
    for upd in ([update] if update else []) + catch_up:
        for index, block in enumerate(upd["blocks"], start=1):
            (out / ("livraison-%d-depuis-%d-bloc%d.ps1" % (delivery, upd["base"], index))).write_bytes(block.encode("utf-8"))
    server = write_server_zip(page, files, delivery, label, with_server_zip)
    write_page(
        page,
        delivery,
        label,
        files,
        full_blocks,
        len(full_b64),
        update,
        manifest["placeholders"],
        preview=changed and not record,
        past=past,
        catch_up=catch_up,
        server=server,
    )
    return {
        "delivery": delivery,
        "changed": changed,
        "files": len(files),
        "full_chars": len(full_b64),
        "full_blocks": len(full_blocks),
        "update": None if not update else {k: v for k, v in update.items() if k != "blocks"},
        "catch_up": [u["base"] for u in catch_up],
        "server_zip": server[0] if server else None,
    }


def catch_up_html(delivery: int, catch_up: List[dict]) -> str:
    """Collapsed updates for a workstation that missed one or more deliveries, with the titles of what it missed."""
    if not catch_up:
        return ""
    parts = []
    for upd in catch_up:
        missed = "".join(
            "<li>Livraison %d : %s</li>" % (n, html.escape(notes_of(n)[0] or "-")) for n in range(upd["base"] + 1, delivery + 1)
        )
        blocks = "".join(
            _codebox(
                "catch%d-%d" % (upd["base"], i),
                b,
                "Mise a jour depuis la livraison %d - bloc %d sur %d" % (upd["base"], i, len(upd["blocks"])),
            )
            for i, b in enumerate(upd["blocks"], start=1)
        )
        parts.append(
            '<details class="step"><summary>Mon poste est à la livraison %d</summary><p>Rattrape en une fois :</p>'
            '<ul>%s</ul><p class="muted">%d fichier(s) modifié(s), %d retiré(s).</p>%s</details>'
            % (upd["base"], missed, len(upd["changed"]), len(upd["removed"]), blocks)
        )
    return (
        '<details class="step"><summary>Poste à une livraison plus ancienne</summary>'
        '<p class="muted">Le numéro installé est en bas de l\'application.</p>%s</details>' % "".join(parts)
    )


def _codebox(block_id: str, text: str, label: str) -> str:
    return (
        '<div class="codebox"><div class="codehead"><span>%s</span><span class="size">%s Ko</span>'
        '<button class="copy" data-target="%s">Copier</button></div><pre id="%s">%s</pre></div>'
        % (html.escape(label), max(1, round(len(text) / 1024)), block_id, block_id, html.escape(text))
    )


def logo_html(logo: Optional[Path] = None) -> str:
    """Etape pliee : un bloc PowerShell qui range le logo de la maison dans le dossier brand du poste.

    Le fichier vit dans le depot du site, a cote de la page ; il n'entre jamais dans le depot de
    l'application ni dans la livraison, et aucune mise a jour ne le touche.
    """
    logo = logo or next((p for p in (LOGO_FILE, LOGO_FILE.with_suffix(".svg")) if p.is_file()), LOGO_FILE)
    if not logo.is_file():
        return ""
    data = base64.b64encode(logo.read_bytes()).decode("ascii")
    lines = "\n".join(data[i : i + LINE] for i in range(0, len(data), LINE))
    script = (
        "& {\n"
        "$dir = Join-Path $env:USERPROFILE 'ito-production-service-management\\%s'  # adapter si l'installation est ailleurs\n"
        "$data = @'\n%s\n'@\n"
        "[IO.Directory]::CreateDirectory($dir) | Out-Null\n"
        "[IO.File]::WriteAllBytes((Join-Path $dir 'logo%s'), [Convert]::FromBase64String(($data -replace '\\s', '')))\n"
        'Write-Host "Logo range dans $dir : actualiser la page de l\'application." -ForegroundColor Green\n'
        "}\n" % (BRAND_DIR.replace("/", "\\"), lines, logo.suffix)
    )
    return (
        '<details class="step"><summary>Logo de la maison dans le bandeau et dans l\'onglet (une seule fois)</summary>'
        "<p>Coller ce bloc dans Windows PowerShell : il range le logo dans "
        "<code class=\"inline\">%s</code>, qu'aucune livraison ne touche. Recharger la page de l'application suffit.</p>%s</details>"
        % (html.escape(BRAND_DIR.replace("/", "\\") + "\\logo" + logo.suffix), _codebox("logo", script, "Logo - bloc unique"))
    )


STYLE = """
  :root {{ color-scheme: dark; }}
  * {{ box-sizing: border-box; }}
  body {{ margin:0; background:#0d1117; color:#e6edf3; font:15px/1.55 -apple-system,Segoe UI,Roboto,Helvetica,Arial,sans-serif; }}
  .wrap {{ max-width: 940px; margin: 0 auto; padding: 32px 20px 80px; }}
  h1 {{ font-size: 22px; margin: 0 0 4px; color:#7fd2a8; }}
  h2 {{ font-size: 17px; margin: 34px 0 8px; }}
  p, li {{ color:#c2ccd6; }}
  ol, ul {{ margin: 6px 0 0; padding-left: 20px; }} li {{ margin: 4px 0; }}
  code.inline {{ background:#21262d; padding:1px 6px; border-radius:5px; color:#e6edf3; font:12px/1.4 SFMono-Regular,Consolas,monospace; }}
  .codebox {{ margin-top: 12px; border:1px solid #21262d; border-radius:10px; overflow:hidden; }}
  .codehead {{ display:flex; align-items:center; gap:10px; background:#161b22; padding:8px 10px 8px 14px; font-size:13px; color:#c2ccd6; }}
  .codehead span:first-child {{ flex:1; }}
  .size {{ color:#8b949e; }}
  pre {{ margin:0; background:#010409; padding:14px; overflow:auto; max-height: 180px; font:12px/1.5 SFMono-Regular,Consolas,monospace; color:#c9d1d9; }}
  .copy {{ background:#238636; color:#fff; border:0; border-radius:7px; padding:7px 14px; font-size:13px; font-weight:600; cursor:pointer; }}
  a.dl {{ display:inline-block; background:#238636; color:#fff; border-radius:7px; padding:7px 14px; font-weight:600; text-decoration:none; }}
  .copy:hover {{ background:#2ea043; }} .copy.done {{ background:#1f6feb; }}
  .tag {{ display:inline-block; font-size:12px; font-weight:700; padding:2px 9px; border-radius:20px; background:#1f6feb22; color:#8ab4f8; border:1px solid #1f6feb55; vertical-align:middle; margin-left:8px; }}
  .muted {{ color:#8b949e; font-size:13px; }}
  a {{ color:#7fd2a8; }}
  details {{ margin-top:8px; }} summary {{ cursor:pointer; color:#8b949e; font-size:14px; }}
  details.step {{ margin-top:18px; border:1px solid #21262d; border-radius:10px; padding:10px 14px; background:#0f141a; }}
  details.step > summary {{ color:#e6edf3; font-size:15px; font-weight:600; }}
  details.step[open] > summary {{ margin-bottom:8px; }}
  .notes {{ border-left:3px solid #7fd2a8; padding:4px 0 4px 14px; margin:10px 0 14px; }}
  .notes p {{ margin:4px 0; }} ul.journal > li {{ margin:10px 0; }}
  .fil {{ font-size:13px; color:#8b949e; margin:0 0 10px; }}
  .fil a {{ color:#8b949e; text-decoration:none; }} .fil a:hover {{ color:#e6edf3; }}
  .fil span {{ margin:0 7px; color:#30363d; }}
  .lead {{ color:#8b949e; margin:2px 0 0; }}
  nav.sub {{ display:flex; gap:6px; margin: 14px 0 22px; border-bottom:1px solid #21262d; flex-wrap: wrap; }}
  nav.sub a {{ padding:8px 14px; text-decoration:none; color:#8b949e; border-bottom:2px solid transparent; font-size:14px; }}
  nav.sub a:hover {{ color:#e6edf3; }}
  nav.sub a.on {{ color:#e6edf3; border-bottom-color:#7fd2a8; font-weight:600; }}
  .demo {{ display:grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap:12px; margin-top:12px; }}
  .demo a.open {{ display:block; background:#161b22; border:1px solid #2f6f50; border-radius:10px; padding:12px 16px; text-decoration:none; }}
  .demo a.open:hover {{ background:#1b2a22; }}
  .demo strong {{ display:block; color:#e6edf3; font-size:15px; }}
  .demo span {{ color:#8b949e; font-size:13px; }}
  table {{ border-collapse: collapse; margin-top: 10px; width: 100%; }}
  th, td {{ text-align: left; padding: 7px 10px; border-bottom: 1px solid #21262d; font-size: 14px; color:#c2ccd6; }}
  th {{ color:#8b949e; font-weight:600; font-size:13px; }}
"""

# La page posee sur le poste : elle ne depend ni du site ni du reseau, et ne porte aucun bloc d'installation.
LOCAL_PAGE_TEMPLATE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ITO Production Service Management - livraison {delivery}</title>
<style>{style}</style>
</head>
<body>
<div class="wrap">
  <h1>ITO Production Service Management <span class="tag">livraison {delivery}</span></h1>
  <p class="muted">Pages posees sur ce poste le {label}. Elles ne dependent d'aucun site : elles s'ouvrent meme hors reseau.</p>

  <div class="demo">
    <a class="open" href="prototype.html"><strong>Prototype de la specification</strong><span>Ce qui a ete montre en atelier, donnees fictives</span></a>
    <a class="open" href="http://localhost:{port}/"><strong>L'application</strong><span>Une fois lancee par lancer-local.ps1</span></a>
  </div>

  <h2>Ce que l'application fait</h2>
  <p>Elle tient le suivi mensuel des effectifs de CTO OFFICE - Finance : chaque slot budgetaire et la personne qui le
  tient, le budget fige, le reel du mois puis la projection, les ecarts a expliquer par le responsable d'equipe, les
  demandes a la finance centrale et leurs decisions. Elle reprend la V2 du prototype, validee en atelier.</p>
  <table>
    <tr><th>Ce qui est fait (lot 1)</th><th>De quoi il s'agit</th></tr>
    <tr><td>Connexion</td><td>SSO de la banque, ou choix de la personne sur un poste (View as)</td></tr>
    <tr><td>People</td><td>Les personnes et leurs roles : finance centrale, responsable d'equipe, administrateur technique</td></tr>
    <tr><td>Audit</td><td>Chaque ecriture laisse sa trace, lue en phrases, journal scelle</td></tr>
    <tr><td>Logs</td><td>Le journal technique, pour l'administrateur technique</td></tr>
    <tr><td>Data copy</td><td>Les donnees d'une installation copiees dans une autre</td></tr>
  </table>

  <h2>Ce qui vient ensuite</h2>
  <ul>
    <li>Lot 2 : le chargement des fichiers du metier (catalogue des services, registre des contrats, fichier budget) par Data Platform, avec l'historique.</li>
    <li>Lot 3 : les grilles Contracts et Budget, avec des regroupements predefinis et libres.</li>
  </ul>
</div>
</body>
</html>
"""


def local_pages(delivery: int, label: str, port: int = 8809) -> Dict[str, bytes]:
    """Les pages a poser sur le poste : la page du projet, et le prototype de la specification."""
    if not PROTO_FILE.is_file():
        return {}
    index = LOCAL_PAGE_TEMPLATE.format(delivery=delivery, label=html.escape(label), port=port, style=STYLE.format())
    return {"index.html": index.encode("utf-8"), "prototype.html": PROTO_FILE.read_bytes()}


PAGES_SCRIPT = """& {
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression
$dir = Join-Path $env:USERPROFILE '%s'
$data = @'
%s
'@
[IO.Directory]::CreateDirectory($dir) | Out-Null
$flux = New-Object IO.MemoryStream(, [Convert]::FromBase64String(($data -replace '\\s', '')))
$zip = New-Object IO.Compression.ZipArchive($flux)
foreach ($e in $zip.Entries) {
  if ($e.FullName.StartsWith('.iaprojecthub/')) { continue }
  $ms = New-Object IO.MemoryStream; $s = $e.Open(); $s.CopyTo($ms); $s.Dispose()
  [IO.File]::WriteAllBytes((Join-Path $dir $e.FullName), $ms.ToArray())
}
$zip.Dispose(); $flux.Dispose()
Write-Host "Pages posees dans $dir" -ForegroundColor Green
# Ouvrir tout seul est un confort : si le poste n'a pas de navigateur par defaut, on dit ou aller plutot que
# de finir sur une erreur rouge alors que les pages sont bien ecrites.
try { Start-Process (Join-Path $dir 'index.html') } catch { Write-Host "Ouvrir a la main : $dir\\index.html" -ForegroundColor Yellow }
}
"""


def pages_html(delivery: int, label: str) -> str:
    """Etape pliee : un bloc PowerShell qui pose les pages du projet sur le poste, sans rien telecharger.

    Le poste n'atteint pas toujours le site, et une salle de reunion encore moins : les pages voyagent donc
    comme le reste de la livraison, en texte colle dans la console. Le prototype vient de l'atelier et vit a
    cote de la page du site, jamais dans ce depot.
    """
    pages = local_pages(delivery, label)
    if not pages:
        return ""
    payload = base64.b64encode(build_zip(pages, {"delivery": delivery, "date": label, "pages": sorted(pages)})).decode("ascii")
    script = PAGES_SCRIPT % (PAGES_DIR, "\n".join(payload[i : i + LINE] for i in range(0, len(payload), LINE)))
    where = "%USERPROFILE%" + "\\" + PAGES_DIR
    return (
        '<p>Page du projet et prototype, lisibles hors réseau, dans <code class="inline">'
        + html.escape(where)
        + "</code>.</p>"
        + _codebox("pages", script, "Pages du projet - bloc unique")
    )


def write_page(
    page: Path,
    delivery: int,
    label: str,
    files: Dict[str, bytes],
    full_blocks: List[str],
    full_chars: int,
    update: Optional[dict],
    keys: List[str],
    preview: bool,
    past: Optional[List[dict]] = None,
    catch_up: Optional[List[dict]] = None,
    server: Optional[Tuple[str, int]] = None,
) -> None:
    page.parent.mkdir(parents=True, exist_ok=True)
    full = "".join(
        _codebox("full%d" % i, b, "Livraison complete - bloc %d sur %d" % (i, len(full_blocks))) for i, b in enumerate(full_blocks, start=1)
    )
    update_html = '<p class="muted">Pas de mise à jour partielle pour cette livraison : prendre l\'installation complète.</p>'
    if update:
        changed = "".join('<li><code class="inline">%s</code></li>' % html.escape(p) for p in update["changed"][:60])
        more = "<li>... et %d autre(s)</li>" % (len(update["changed"]) - 60) if len(update["changed"]) > 60 else ""
        removed = "".join('<li><code class="inline">%s</code> (retiré)</li>' % html.escape(p) for p in update["removed"])
        update_html = (
            "<p>Poste à la livraison <strong>%d</strong> : coller le(s) bloc(s) dans l'ordre, puis relancer.</p>"
            "<details><summary>%d fichier(s) modifié(s), %d retiré(s)</summary><ul>%s%s%s</ul></details>%s"
            % (
                update["base"],
                len(update["changed"]),
                len(update["removed"]),
                changed,
                more,
                removed,
                "".join(
                    _codebox(
                        "upd%d" % i, b, "Mise a jour depuis la livraison %d - bloc %d sur %d" % (update["base"], i, len(update["blocks"]))
                    )
                    for i, b in enumerate(update["blocks"], start=1)
                ),
            )
        )
    values = ""
    if keys:
        values = (
            '<h2>Valeurs du poste</h2><p>Ecrire ces valeurs dans <code class="inline">valeurs-bnp.psd1</code>'
            " a la racine du depot ; ce fichier n'est jamais livre ni ecrase.</p><ul>%s</ul>"
            % "".join('<li><code class="inline">%s</code></li>' % html.escape(k) for k in keys)
        )
    current_notes, journal = notes_html(delivery, label, past or [])
    page.write_text(
        PAGE_TEMPLATE.format(
            delivery=delivery,
            label=html.escape(label),
            nfiles=len(files),
            full_kb=round(full_chars / 1024),
            nblocks=len(full_blocks),
            full=full,
            update=update_html,
            values=values,
            logo=logo_html(),
            pages=pages_html(delivery, label),
            style=STYLE.format(),
            notes=current_notes,
            journal=journal,
            server=server_zip_html(*server) if server else "",
            catch_up=catch_up_html(delivery, catch_up or []),
            status='<p class="muted">Aperçu non enregistré comme livraison.</p>' if preview else "",
        ),
        encoding="utf-8",
    )


PAGE_TEMPLATE = """<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>ITO Production Service Management - Installer</title>
<style>{style}</style>
</head>
<body>
<div class="wrap">
  <p class="fil"><a href="/kit/">Kit BNP</a><span>/</span>ITO Production Service Management</p>
  <h1>ITO Production Service Management <span class="tag">livraison {delivery}</span></h1>
  <p class="lead">Suivi mensuel des effectifs de CTO OFFICE - Finance.</p>
  <nav class="sub"><a class="on" href="/kit-apps/ito-production-service-management/">Installer</a><a href="/kit-apps/ito-production-service-management-proto/">Prototype</a></nav>
  {status}

  <h2>1. Mettre à jour</h2>
  <p>Depuis le zip GitHub (dépôt public créé à la demande) : le bloc unique de la page
  <a href="/kit-apps/tous-les-projets/">Tous les projets</a>, le même pour toutes les applications. Sinon, coller ici :</p>
  {update}
  {catch_up}

  <h2>2. Lancer</h2>
  <p>Dans le dossier du dépôt :</p>
  <div class="codebox"><div class="codehead"><span>Lancer</span><button class="copy" data-target="run">Copier</button></div><pre id="run">powershell -ExecutionPolicy Bypass -File tools\\local\\lancer-local.ps1</pre></div>
  <p class="muted">S'ouvre sur <code class="inline">http://localhost:8809</code>. Une base neuve n'a aucune donnée fictive : <code class="inline">TECHADMIN</code> (administrateur technique) seul, qui charge les fichiers du métier (Business files) et déclare les autres dans People. Ctrl+C arrête.</p>
  <details class="step"><summary>Options du lanceur</summary>
  <table>
    <tr><td><code class="inline">-Vide</code></td><td>Repart d'une base vide, l'administrateur technique seul (la base copiée dans data\\backups avant, même si des personnes y sont déclarées)</td></tr>
    <tr><td><code class="inline">-Reset</code></td><td>Remet la démonstration et ses données fictives</td></tr>
    <tr><td><code class="inline">-Port 8010</code></td><td>Le port 8809 est déjà pris</td></tr>
    <tr><td><code class="inline">-IndexUrl &lt;adresse&gt;</code></td><td>Miroir interne des paquets Python</td></tr>
    <tr><td><code class="inline">-Proxy &lt;adresse&gt;</code></td><td>Proxy pour atteindre ce miroir</td></tr>
    <tr><td><code class="inline">-Diagnostic</code></td><td>Vérifie l'accès au miroir, sans rien installer</td></tr>
  </table>
  </details>
  <details class="step"><summary>Poste sans internet : le miroir interne (une seule fois)</summary>
  <div class="codebox"><div class="codehead"><span>Miroir interne</span><button class="copy" data-target="mirror">Copier</button></div><pre id="mirror">Copy-Item .\\valeurs-bnp.example.psd1 .\\valeurs-bnp.psd1
notepad .\\valeurs-bnp.psd1
powershell -ExecutionPolicy Bypass -File tools\\local\\lancer-local.ps1 -Diagnostic</pre></div>
  <p class="muted">Clés <code class="inline">PYPI_MIRROR</code> (se termine par <code class="inline">/simple</code>) et
  <code class="inline">PIP_PROXY</code>. <code class="inline">valeurs-bnp.psd1</code> n'est jamais livré ni écrasé.</p>
  </details>

  <h2>3. Poser les pages sur le poste</h2>
  {pages}
  {logo}
  {values}

  <h2>4. Zip du serveur, quand il en faut un</h2>
  <p>Sur le poste, après avoir testé : <code class="inline">powershell -ExecutionPolicy Bypass -File tools\\local\\zip-livraison.ps1</code>
  (dans <code class="inline">%USERPROFILE%\\livraisons-serveur</code>, avec les valeurs de la banque).</p>
  {server}

  <details class="step"><summary>Installation complète (première fois ou réinstallation) <span class="tag">{nblocks} bloc(s)</span></summary>
  <ol>
    <li>Ouvrir <strong>Windows PowerShell</strong> (pas en administrateur).</li>
    <li>Coller les blocs dans l'ordre, Entrée après chacun : le dernier vérifie l'ensemble puis écrit le dépôt.</li>
    <li>Destination : <code class="inline">C:\\Users\\&lt;toi&gt;\\ito-production-service-management</code> (dossier local ; une installation trouvée dans Documents ou sur le réseau y est recopiée). Ailleurs : taper d'abord
    <code class="inline">$Target = 'C:\\chemin\\ito-production-service-management'</code>.</li>
  </ol>
  <p class="muted">{nfiles} fichiers, {full_kb} Ko. Jamais touchés : <code class="inline">.env</code>,
  <code class="inline">data\\</code>, <code class="inline">.venv</code>, le logo du poste.</p>
  {full}
  </details>

  <h2>À propos</h2>
  {notes}
  <details class="step"><summary>Ce que couvre l'application</summary>
  <table>
    <tr><td>Connexion</td><td>SSO de la banque ; sur un poste, View as dans le menu du compte</td></tr>
    <tr><td>People</td><td>Personnes et rôles ; la finance centrale et l'administrateur technique sont deux personnes</td></tr>
    <tr><td>Audit</td><td>Chaque écriture laisse sa trace ; le journal est vérifié chaque heure</td></tr>
    <tr><td>Logs, Data copy</td><td>Pour l'administrateur technique seulement</td></tr>
  </table>
  </details>
  <details class="step"><summary>Pas encore branché</summary>
  <ul>
    <li>Les grilles Contracts et Budget (lot 3).</li>
  </ul>
  </details>
  <details class="step"><summary>Ce que le script garantit</summary>
  <ul>
    <li>Un fichier modifié sur le poste n'est jamais écrasé : la nouvelle version arrive à côté (<code class="inline">.iaprojecthub-new</code>).</li>
    <li>Un fichier retiré n'est supprimé que s'il n'a pas été modifié.</li>
    <li><code class="inline">.env</code>, <code class="inline">data\\</code>, <code class="inline">.venv</code>,
    <code class="inline">valeurs-bnp.psd1</code> et <code class="inline">config\\branding\\</code> ne sont jamais touchés.</li>
    <li>Bilan final : créés, mis à jour, identiques, en conflit, supprimés.</li>
  </ul>
  </details>
  <details class="step"><summary>Journal des livraisons</summary>
  {journal}
  </details>
</div>
<script>
  document.querySelectorAll('.copy').forEach(function(btn){{
    btn.addEventListener('click', function(){{
      var el = document.getElementById(btn.dataset.target);
      navigator.clipboard.writeText(el.textContent).then(function(){{
        btn.textContent='Copié'; btn.classList.add('done');
        setTimeout(function(){{ btn.textContent='Copier'; btn.classList.remove('done'); }}, 1800);
      }});
    }});
  }});
</script>
</body>
</html>
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--record", action="store_true", help="record this state as a new delivery number")
    parser.add_argument("--page", default=str(DEFAULT_PAGE), help="where to write the page of the blocks (tools/delivery/out/ by default)")
    parser.add_argument("--server-zip", action="store_true", help="also put the server zip next to the page (on demand)")
    parser.add_argument("--chunk-kb", type=int, default=DEFAULT_CHUNK_CHARS // 1000, help="maximum size of one block")
    parser.add_argument("--root", help=argparse.SUPPRESS)
    parser.add_argument("--history", help=argparse.SUPPRESS)
    parser.add_argument("--out", help=argparse.SUPPRESS)
    args = parser.parse_args()
    set_paths(Path(args.root) if args.root else None, Path(args.history) if args.history else None, Path(args.out) if args.out else None)
    result = build(args.record, Path(os.path.expanduser(args.page)), args.chunk_kb * 1000, args.server_zip)
    print(json.dumps(result, indent=1))


if __name__ == "__main__":
    main()
