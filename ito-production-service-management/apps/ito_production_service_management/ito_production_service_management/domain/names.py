"""How a name of a person is written (the kit owner, 14/10/2026): the first word is the first name, its first letter in
capitals (each part of Jean-Pierre too), the rest is the last name, all in capitals, however it was typed.

Applied when a person is written (services/admin.py) and when a name is read (models.PersonName): the names already
in the base stay as they were typed, and are shown the same way ("si en base ce n'est pas changé c'est pas grave mais
ça doit être fait à l'affichage").
"""

from __future__ import annotations

import re
import unicodedata

LETTERS = re.compile(r"[^\W\d_]+")


def person_name(typed: str, login: str = "") -> str:
    """ "jean-pierre de la fontaine" gives "Jean-Pierre DE LA FONTAINE". Nothing typed, the login itself, or one word
    without a small letter, a dot nor a digit to tell it from a login (a person declared before anybody knows their
    name: TECH1, HUGO.LAMBERT), kept as it is."""
    words = (typed or "").split()
    if not words or (login and typed.strip().upper() == login.strip().upper()):
        return (typed or "").strip()
    if len(words) == 1 and (not any(c.islower() for c in words[0]) or re.search(r"[.\d]", words[0])):
        return words[0]
    first = LETTERS.sub(lambda part: part.group(0).capitalize(), words[0])
    return " ".join([first] + [word.upper() for word in words[1:]])


def plain(text: str) -> str:
    """A name compared without its case, its accents or its double spaces: "Élodie  Martin" = "elodie martin"."""
    folded = unicodedata.normalize("NFKD", text or "")
    return " ".join("".join(c for c in folded if not unicodedata.combining(c)).casefold().split())


def surname(name: str) -> str:
    """The last name of a person, to sort by it (consigne du 09/11/2026): every word after the first, as person_name writes it."""
    words = name.split()
    return plain(" ".join(words[1:] or words))
