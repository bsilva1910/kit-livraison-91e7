"""Standard codes: a value written in any usual form gives the same code in every source, so that the sources can be
compared or linked without conversion. One type per standard; a new one = a normaliser here and a line in TYPES.

    country   ISO 3166-1 alpha-2   FR     from FR, FRA, 250, France, french republic, Allemagne...
    currency  ISO 4217             EUR    from EUR, eur, 978, Euro, euros, €...
    language  ISO 639-1            en     from en, eng, English, Anglais...
    lei       ISO 17442            20 characters, checked with its two control digits (ISO 7064 mod 97-10)

A value not recognised is kept as given (reported with the load), until the technical administrator gives it a code
on the Data quality screen: the rule "this writing = this code" is then applied to every source (Rules below).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Callable, Dict, Iterable, List, Mapping, Optional, Tuple

from bnp_data.standards_data import COUNTRIES, CURRENCIES, LANGUAGES

COUNTRY, CURRENCY, LANGUAGE, LEI = "country", "currency", "language", "lei"


def simplify(value: str) -> str:
    """Lower case, no accent, no punctuation, single spaces: "  Côte d'Ivoire " -> "cote d ivoire"."""
    spaced = re.sub(r"[^\w]|_", " ", value.replace("&", " and "))  # every sign apart, the typographic apostrophe of Excel included
    plain = unicodedata.normalize("NFKD", spaced).encode("ascii", "ignore").decode("ascii").lower()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", plain).split())


def _index(entries: Iterable[tuple], code_of: Callable[[tuple], str], extra: Dict[str, str]) -> Dict[str, str]:
    found: Dict[str, str] = {}
    for entry in entries:
        for form in entry:
            if form:
                found.setdefault(simplify(form), code_of(entry))
    found.update({simplify(k): v for k, v in extra.items()})
    return found


_COUNTRIES = _index(
    COUNTRIES,
    lambda e: e[0],
    {
        "UK": "GB",
        "Great Britain": "GB",
        "England": "GB",
        "Britain": "GB",
        "Royaume Uni": "GB",
        "USA": "US",
        "United States of America": "US",
        "Etats Unis": "US",
        "Holland": "NL",
        "Russia": "RU",
        "South Korea": "KR",
        "Korea": "KR",
        "North Korea": "KP",
        "Vietnam": "VN",
        "Czech Republic": "CZ",
        "Turkey": "TR",
        "Iran": "IR",
        "Taiwan": "TW",
        "Hong Kong": "HK",
        "Macau": "MO",
        "Syria": "SY",
        "Laos": "LA",
        "Bolivia": "BO",
        "Venezuela": "VE",
        "Tanzania": "TZ",
        "Moldova": "MD",
        "Ivory Coast": "CI",
        "Cote d Ivoire": "CI",
        # usual French forms outside the standard (the French names of the standard are already known)
        "Angleterre": "GB",
        "Grande Bretagne": "GB",
        "Royaume Uni de Grande Bretagne": "GB",
        "Etats Unis d Amerique": "US",
        "Amerique": "US",
        "Hollande": "NL",
        "Russie": "RU",
        "Coree du Sud": "KR",
        "Coree": "KR",
        "Coree du Nord": "KP",
        "Tchequie": "CZ",
        "Republique tcheque": "CZ",
        "Syrie": "SY",
        "Taiwan Province de Chine": "TW",
        "Hong Kong Chine": "HK",
        "Macao": "MO",
        "Bolivie": "BO",
        "Tanzanie": "TZ",
        "Moldavie": "MD",
        "Iran Republique islamique d": "IR",
        "Bosnie Herzegovine": "BA",
        "Bosnia and Herzegovina": "BA",
        "Emirats arabes unis": "AE",
        "UAE": "AE",
    },
)
_CURRENCIES = _index(
    CURRENCIES,
    lambda e: e[0],
    {
        "Euros": "EUR",
        "Dollar": "USD",
        "Dollars": "USD",
        "US Dollars": "USD",
        "Dollar US": "USD",
        "Pound": "GBP",
        "Pounds": "GBP",
        "Sterling": "GBP",
        "Livre sterling": "GBP",
        "Yen": "JPY",
        "Swiss franc": "CHF",
        "Swiss francs": "CHF",
        "Franc suisse": "CHF",
        "Yuan": "CNY",
        "Renminbi": "CNY",
        "RMB": "CNY",
        # usual French forms
        "Dollar des Etats Unis": "USD",
        "Dollar americain": "USD",
        "Dollars americains": "USD",
        "Livre": "GBP",
        "Livres sterling": "GBP",
        "Livre anglaise": "GBP",
        "Yen japonais": "JPY",
        "Francs suisses": "CHF",
        "Yuan renminbi": "CNY",
        "Dollar canadien": "CAD",
        "Dollar australien": "AUD",
        "Couronne suedoise": "SEK",
        "Couronne norvegienne": "NOK",
        "Couronne danoise": "DKK",
        "Roupie indienne": "INR",
    },
)
_SYMBOLS = {"€": "EUR", "$": "USD", "US$": "USD", "£": "GBP", "¥": "JPY", "Fr.": "CHF", "₹": "INR", "₩": "KRW"}
_LANGUAGES = _index(
    LANGUAGES,
    lambda e: e[0],
    {
        "Anglais": "en",
        "Francais": "fr",
        "Allemand": "de",
        "Espagnol": "es",
        "Italien": "it",
        "Neerlandais": "nl",
        "Hollandais": "nl",
        "Portugais": "pt",
        "Dutch": "nl",
        "Flemish": "nl",
        "Flamand": "nl",
    },
)
_LEI = re.compile(r"^[A-Z0-9]{18}[0-9]{2}$")


def lei_valid(code: str) -> bool:
    """ISO 7064 mod 97-10: letters as numbers (A = 10 ... Z = 35), the whole number modulo 97 gives 1."""
    return bool(_LEI.match(code)) and int("".join(str(int(c, 36)) for c in code)) % 97 == 1


def country(value: str) -> Optional[str]:
    return _COUNTRIES.get(simplify(value))


def currency(value: str) -> Optional[str]:
    return _SYMBOLS.get(value.strip()) or _CURRENCIES.get(simplify(value))


def language(value: str) -> Optional[str]:
    return _LANGUAGES.get(simplify(value))


def lei(value: str) -> Optional[str]:
    code = re.sub(r"[\s-]", "", value).upper()
    return code if lei_valid(code) else None


TYPES: Dict[str, Callable[[str], Optional[str]]] = {COUNTRY: country, CURRENCY: currency, LANGUAGE: language, LEI: lei}
LABELS = {COUNTRY: "country (ISO 3166)", CURRENCY: "currency (ISO 4217)", LANGUAGE: "language (ISO 639-1)", LEI: "LEI (ISO 17442)"}


Rules = Mapping[Tuple[str, str], str]  # (type, simplified writing) -> code; "" = not a code (kept as given, not reported)
NOT_A_CODE = ""


def normalise(kind: str, value: str) -> Optional[str]:
    """The standard code of a value, or None when it is not recognised."""
    return TYPES[kind](value)


def is_code(kind: str, value: str) -> bool:
    """The value is already the standard code itself (FR, EUR, en, a valid LEI)."""
    return bool(value) and normalise(kind, value) == value


_NAMES: Dict[str, List[Tuple[str, str]]] = {
    COUNTRY: [(e[0], e[3]) for e in COUNTRIES],
    CURRENCY: [(e[0], e[2]) for e in CURRENCIES],
    LANGUAGE: [(e[0], e[3]) for e in LANGUAGES],
    LEI: [],
}


def choices(kind: str) -> List[Tuple[str, str]]:
    """The codes of a type with their English name, to choose from (none for the LEI: it is typed)."""
    return _NAMES[kind]
