"""The application that carries this copy of bnp-data: its folder and its settings, read in its pyproject.toml.

bnp-data lives in each application as an exact copy (libs/datalayer/bnp_data, python -m bnp_data.sync). What differs from
one application to the other is said once, in the application's pyproject.toml, never in an environment variable:

    [tool.bnp-data]
    prefix = "sc"     # the staging tables of the application: sc_src_loads, sc_src_records (2 to 10 lowercase letters)
    prefix = ""       # an application alone in its own schema (Data): source_loads, source_records, no prefix (0.8.0)

The folder of the application is the first one above this package that holds a pyproject.toml (the same rule as
bnp_ui.app_version): config/sources/ (the declared sources) and config/queries/ (the query files) are read there.
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path
from typing import Any, Dict, Optional

PREFIX = re.compile(r"^([a-z]{2,10})?$")  # empty: the application has its own schema, its tables need no prefix


class SettingMissing(Exception):
    """The application does not say what bnp-data needs ([tool.bnp-data] of its pyproject.toml)."""


def root(start: Optional[Path] = None) -> Path:
    """The folder of the application: the first one above `start` (this package by default) holding a pyproject.toml."""
    here = (start or Path(__file__)).resolve()
    for folder in (here, *here.parents):
        if (folder / "pyproject.toml").is_file():
            return folder
    raise SettingMissing("No pyproject.toml above %s: bnp_data must live in an application (libs/datalayer/bnp_data)." % here)


def settings(folder: Optional[Path] = None) -> Dict[str, Any]:
    """The table [tool.bnp-data] of the application's pyproject.toml (empty when there is none)."""
    data = tomllib.loads(((folder or root()) / "pyproject.toml").read_text(encoding="utf-8"))
    found = data.get("tool", {}).get("bnp-data", {})
    return dict(found) if isinstance(found, dict) else {}


def prefix(folder: Optional[Path] = None) -> str:
    """The prefix of the staging tables of the application: refused when absent or malformed, so that two applications
    never share a table by mistake and a copy never starts on tables it does not own. An empty prefix, written as
    such, says the application is alone in its own schema: its tables carry no prefix (0.8.0, 19/11/2026)."""
    value = settings(folder).get("prefix")
    if not isinstance(value, str) or not PREFIX.match(value):
        raise SettingMissing(
            '[tool.bnp-data] prefix = "<2 to 10 lowercase letters, or empty in its own schema>" is required in %s'
            % ((folder or root()) / "pyproject.toml")
        )
    return value


def config(name: str, folder: Optional[Path] = None) -> Path:
    """A folder of config/ of the application (sources, queries, columns)."""
    return (folder or root()) / "config" / name
