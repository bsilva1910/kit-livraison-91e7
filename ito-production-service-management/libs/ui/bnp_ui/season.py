"""The Seasonal theme: the header of every screen dressed for the season of the day, chosen for everyone in IA Project Hub.

Bruno, 30/10/2026: "quelques changements [...] qui égayent l'expérience utilisateur", then "plusieurs thèmes seraient
disponibles et on pourrait assigner le thème dans les settings d'IA Hub pour définir le thème associé à seasonal pour
tout le monde". 0.13.0 had three seasons and light touches; 0.15.0 follows the review of Claude Design
(design_handoff_bnp_ui_seasonal, Bruno's choices of the same day): sixteen themes over the year, a coloured header with
a scene of icons, animated by default, a chip that names the season, the page in the background the season advises.

The user picks Seasonal in the account menu (Light / Dark / Seasonal); which season it shows is not theirs to pick:

- IA Project Hub answers its choice at HUB_URL/saison.json, {"season": "auto" | "none" | a season} (answer());
- each application names that address in its page, before theme.js (source()):
      {% if season_source %}<meta name="bnp-ui-season-source" content="{{ season_source }}">{% endif %}
- theme.js reads it, keeps it in the browser, and "auto" follows the calendar below (periods(), of()), written the
  same way in theme.js (a test compares them). Without a hub, or a hub that does not answer, Seasonal follows the
  calendar.

When two periods overlap, the higher level wins: an event (Halloween, Easter...) over a month (Movember, Christmas...)
over a season (Spring, Summer...). Every day of the year has a season. The colours are tokens (group Saison, then a
block per season in tokens.css), the scenes are in seasons.js, the header in components.css.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Dict, List, NamedTuple, Tuple

LEVELS = {"season": 1, "month": 2, "event": 3}  # the priority of a period: the higher wins


class Season(NamedTuple):
    key: str  # data-season, the value of the hub
    label: str  # English, like the screens: the chip of the header, the hub in English
    nom: str  # French: IA Project Hub in French, the reference page
    level: str  # season | month | event
    base: str  # light | dark: the background of the page while it lasts (advised by the review)
    header: str  # light | dark: the tone of its header, which says which logo it takes


SEASONS: Tuple[Season, ...] = (
    Season("rentree", "Back to school", "Rentrée", "season", "light", "dark"),
    Season("octobre-rose", "Pink October", "Octobre rose", "month", "light", "dark"),
    Season("halloween", "Halloween", "Halloween", "event", "dark", "dark"),
    Season("movember", "Movember", "Movember", "month", "dark", "dark"),
    Season("noel", "Christmas", "Noël", "month", "light", "dark"),
    Season("nouvel-an", "New Year", "Nouvel an", "event", "dark", "dark"),
    Season("hiver", "Winter", "Hiver", "season", "light", "dark"),
    Season("chandeleur", "Candlemas", "Chandeleur", "event", "light", "dark"),
    Season("ski", "Ski", "Ski", "season", "light", "dark"),
    Season("printemps", "Spring", "Printemps", "season", "light", "light"),
    Season("paques", "Easter", "Pâques", "event", "light", "light"),
    Season("rg", "Roland-Garros", "Roland-Garros", "event", "light", "dark"),
    Season("ete", "Summer", "Été", "season", "light", "dark"),
    Season("fete-musique", "Music Day", "Fête de la musique", "event", "dark", "dark"),
    Season("14-juillet", "Bastille Day", "14 juillet", "event", "light", "dark"),
    Season("tour", "Tour de France", "Tour de France", "month", "light", "light"),
)
BY_KEY: Dict[str, Season] = {s.key: s for s in SEASONS}
AUTO = "auto"
NONE = "none"
PATH = "/saison.json"


def easter(year: int) -> date:
    """Easter Sunday (the Gregorian computation of theme.js)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e, f = b // 4, b % 4, (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741 (the name of the algorithm)
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def periods(year: int) -> List[Tuple[str, date, date]]:
    """The periods of a year, first and last day included: Easter, Roland-Garros (the last Sunday of May, a week either
    side) and the Tour de France (from the first Saturday of July, 22 days) move every year. New Year runs into the
    next one."""
    day = timedelta(days=1)
    may = date(year, 5, 31)
    last_sunday_of_may = may - timedelta(days=(may.weekday() + 1) % 7)
    july = date(year, 7, 1)
    first_saturday_of_july = july + timedelta(days=(5 - july.weekday()) % 7)
    sunday = easter(year)
    return [
        ("rentree", date(year, 9, 1), date(year, 9, 30)),
        ("octobre-rose", date(year, 10, 1), date(year, 10, 24)),
        ("halloween", date(year, 10, 25), date(year, 11, 1)),
        ("movember", date(year, 11, 2), date(year, 11, 30)),
        ("noel", date(year, 12, 1), date(year, 12, 25)),
        ("nouvel-an", date(year, 12, 26), date(year + 1, 1, 6)),
        ("hiver", date(year, 1, 7), date(year, 2, 5)),
        ("ski", date(year, 2, 6), date(year, 3, 7)),
        ("printemps", date(year, 3, 8), date(year, 6, 20)),
        ("paques", sunday - 7 * day, sunday + day),
        ("rg", last_sunday_of_may - 7 * day, last_sunday_of_may + 7 * day),
        ("ete", date(year, 6, 21), date(year, 8, 31)),
        ("tour", first_saturday_of_july, first_saturday_of_july + 22 * day),
        ("chandeleur", date(year, 2, 1), date(year, 2, 3)),
        ("fete-musique", date(year, 6, 19), date(year, 6, 22)),
        ("14-juillet", date(year, 7, 12), date(year, 7, 15)),
    ]


def of(day: date) -> str:
    """The season "auto" shows on that day, as theme.js finds it: the highest level whose period holds the day."""
    best = ""
    for year in (day.year - 1, day.year):
        for key, first, last in periods(year):
            if first <= day <= last and (not best or LEVELS[BY_KEY[key].level] > LEVELS[BY_KEY[best].level]):
                best = key
    return best


def until(day: date) -> date:
    """The last day the season of that day is shown, another one taking over the day after."""
    season, end = of(day), day
    while of(end + timedelta(days=1)) == season:
        end += timedelta(days=1)
    return end


def window(key: str, year: int) -> Tuple[date, date]:
    """The period of a season in a year (New Year: the one that starts in December)."""
    return next((first, last) for k, first, last in periods(year) if k == key)


def choices(year: int, french: bool = False) -> Tuple[Tuple[str, str], ...]:
    """What the hub offers: the calendar, each season with its days of that year, or none (Seasonal then shows the
    light theme)."""

    def label(s: Season) -> str:
        first, last = window(s.key, year)
        return "%s (%s - %s)" % (s.nom if french else s.label, first.strftime("%d/%m"), last.strftime("%d/%m"))

    return (
        ((AUTO, "Automatique (calendrier du kit)" if french else "Automatic (calendar of the kit)"),)
        + tuple((s.key, label(s)) for s in SEASONS)
        + ((NONE, "Aucune : le thème clair" if french else "None: the light theme"),)
    )


def known(choice: str) -> bool:
    return choice in BY_KEY or choice in (AUTO, NONE)


def answer(choice: str) -> Dict[str, str]:
    """The body of saison.json; a choice the kit does not know (a season removed since, Christmas of 0.13.0 now
    noel) is answered "auto"."""
    return {"season": choice if known(choice) else AUTO}


def source(hub_url: str) -> str:
    """The address of saison.json for an application, from the address of the hub (HUB_URL); empty without a hub."""
    hub_url = (hub_url or "").strip().rstrip("/")
    return hub_url + PATH if hub_url.startswith(("http://", "https://")) else ""
