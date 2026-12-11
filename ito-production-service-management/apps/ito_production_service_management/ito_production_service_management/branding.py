"""Logo shown in the header. The repository only has a fictive logo; the bank's logo is dropped by hand on the
workstation in config/branding/ (logo.svg, .png, .jpg or .webp), a folder that a delivery never writes nor overwrites.
Its version for a dark background (dark mode of the kit) goes next to it as logo-dark.svg, .png, .jpg or .webp."""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple

BRAND_DIR = Path(__file__).resolve().parents[3] / "config" / "branding"
LOGO_NAMES = ("logo.svg", "logo.png", "logo.jpg", "logo.jpeg", "logo.webp")
DARK_LOGO_NAMES = tuple(name.replace("logo.", "logo-dark.") for name in LOGO_NAMES)


def logo_file(folder: Optional[Path] = None, names: Tuple[str, ...] = LOGO_NAMES) -> Optional[Path]:
    base = folder or BRAND_DIR
    for name in names:
        candidate = base / name
        if candidate.is_file():
            return candidate
    return None


def dark_logo_file(folder: Optional[Path] = None) -> Optional[Path]:
    """The bank's logo for a dark background; without it, its logo for a white background rather than the fictive one."""
    return logo_file(folder, DARK_LOGO_NAMES) or logo_file(folder)
