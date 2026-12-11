"""Kit UI BNP: the colours, fonts and components shared by every application of the kit."""

from __future__ import annotations

from pathlib import Path

from bnp_ui.cache import StaticCache

__version__ = "0.24.0"
__all__ = ["StaticCache", "app_version", "static_dir", "templates_dir"]

STATIC_DIR = Path(__file__).resolve().parent / "static"
TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
TOKENS_CSS = STATIC_DIR / "tokens.css"
COMPONENTS_CSS = STATIC_DIR / "components.css"
# Where an application serves the kit: <link rel="stylesheet" href="{{ base }}/static/ui/tokens.css">
MOUNT = "/static/ui"


def static_dir() -> str:
    """Folder to mount on MOUNT (FastAPI StaticFiles takes a string)."""
    return str(STATIC_DIR)


def templates_dir() -> str:
    """Folder of the macros of the kit, added to the folders of the Jinja templates of an application (0.8.0):
    {% import "bnp_ui/kit.html" as kit %}."""
    return str(TEMPLATES_DIR)


def app_version(start: str | Path) -> str:
    """The version of the application, read in the first pyproject.toml found from `start` upwards (0.8.1): its
    delivery number since 12/10/2026 (0.<delivery>.0, written by the delivery script). Shown next to the version of
    the kit in the account menu, so that a deployment is checked at a glance. Empty when nothing is readable."""
    import tomllib

    here = Path(start).resolve()
    for folder in (here, *here.parents):
        candidate = folder / "pyproject.toml"
        if candidate.is_file():
            try:
                return str(tomllib.loads(candidate.read_text(encoding="utf-8"))["project"]["version"])
            except (OSError, ValueError, KeyError, TypeError):
                return ""
    return ""
