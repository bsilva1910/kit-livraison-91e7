"""The audit read by the business, as in GovCo ("l'audit doit être fonctionnel et pas technique").

The journal keeps its technical lines (journal.py): an action code, an entity, a key. This module turns each one into
what a person reads: who, did what, on whom or on what, from which value to which value, and why. The lines nobody asked
for, an arrival on the workstation or a change of person with View as, are left out unless they are asked for.

A new action of the application enters TOPICS (the filter), VERBS (the sentence) and, when it is about a new kind of
thing, OBJECTS.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List, Mapping, Set, Tuple

from ito_production_service_management.models import PEOPLE
from ito_production_service_management.services import journal
from ito_production_service_management.services.context import Work

# The topics of the filter, in the order of the screen, each with the actions it gathers
TOPICS: Dict[str, Tuple[str, Tuple[str, ...]]] = {
    # The entries of the business (lots 4 to 12), each topic a menu entry of the BPE
    "contracts": ("Contracts", ("contract.create", "contract.change", "contract.validate", "contract.service")),
    "budget": (
        "Budget",
        (
            "budget.declare",
            "budget.change",
            "budget.drop",
            "budget.derogation",
            "budget.batch",
            "budget.prepare",
            "budget.snapshot",
            "budget.check",
        ),
    ),
    "catalogue": (
        "Catalogue",
        (
            "service.add",
            "service.change",
            "service.keep",
            "service.drop",
            "recertification.open",
            "recertification.close",
            "recertification.answer",
        ),
    ),
    "fields": ("Fields", ("field.add", "field.change", "field.retire", "field.fill")),
    "documents": ("Documents", ("review.add", "review.remove", "document.add", "document.remove")),
    "people": ("People", ("person.declare", "person.create", "person.update", "person.login", "person.email", "session.refused")),
    "views": ("Views kept", ("view.save", "view.reset")),
    "database": (
        "Database",
        (
            "data.check",
            "data.withdraw",
            "file.load",
            "file.unload",
            "database.restore",
            "database.reset",
            "database.export",
            "database.copy",
            "database.empty",
            "journal.check",
            "logs.download",
        ),
    ),
}
# Written by the move from one person to another on the workstation: shown only when asked for
AUTOMATIC = ("session.sign_in", "session.view_as")

# What each action says, the object put in after
VERBS: Dict[str, str] = {
    "journal.check": "checked the journal",
    "person.declare": "declared",
    "person.create": "declared",
    "person.update": "changed the access of",
    "person.login": "changed the login of",
    "person.email": "took from the SSO the email of",
    "session.refused": "signed in through the SSO, with no access to ITO Production Service Management",
    "session.sign_in": "opened the application",
    "session.view_as": "took the workstation as",
    "database.restore": "put the database back from the copy",
    "database.reset": "deleted the database and started again from a new one:",
    "database.export": "exported a copy of all the data of",
    "database.copy": "replaced all the data with the copy exported from",
    "database.empty": "emptied the database, the technical administrators alone kept, in",
    "data.check": "checked on Data the file",
    "data.withdraw": "tried again to withdraw from Data Platform the loads of the files undone",
    "file.load": "loaded the file",
    "file.unload": "undid the load of the file",
    "logs.download": "downloaded the technical journal",
    "view.save": "kept their view of the page",
    "view.reset": "went back to the default view of the page",
    "contract.create": "created the contract",
    "contract.change": "changed the contract",
    "contract.validate": "validated the contract",
    "contract.service": "changed the services of the contract",
    "budget.declare": "declared the exercise",
    "budget.change": "changed the budget line",
    "budget.drop": "put back what the file says on the budget line",
    "budget.derogation": "changed the derogation of the budget line",
    "budget.batch": "applied a formula to lines of",
    "budget.prepare": "prepared the exercise",
    "budget.snapshot": "took a snapshot of",
    "budget.check": "looked at the alert on the budget line",
    "service.add": "added to the catalogue the service",
    "service.change": "changed the service",
    "service.keep": "kept over the file the changes of the service",
    "service.drop": "put back what the file says on the service",
    "recertification.open": "opened the recertification",
    "recertification.close": "closed the recertification",
    "recertification.answer": "answered the recertification for the service",
    "field.add": "added the field",
    "field.change": "changed the field",
    "field.retire": "retired the field",
    "field.fill": "filled the fields of",
    "review.add": "added a service review to the contract",
    "review.remove": "removed a service review of the contract",
    "document.add": "added the common document",
    "document.remove": "removed the common document",
}


@dataclass(frozen=True)
class Line:
    at: datetime
    who: str
    verb: str
    object: str
    before: str
    after: str
    note: str
    on_behalf_of: str
    action: str

    @property
    def sentence(self) -> str:
        return ("%s %s" % (self.verb, self.object)).strip()


def _renames(session: Work) -> Dict[str, str]:
    """The logins changed since, each one to the login the person holds now: the journal is sealed and keeps the old
    ones, the names are found back through them."""
    moves = [
        (str(e.details.get("before") or ""), str(e.details.get("after") or ""))
        for e in reversed(journal.read(session, action="person.login", limit=5000))
    ]
    now: Dict[str, str] = {}
    for before, after in moves:
        for old, new in list(now.items()):
            if new == before:
                now[old] = after
        now[before] = after
    return now


def _people(session: Work, renames: Mapping[str, str]) -> Dict[str, str]:
    people = {p.login: p.name or p.login for p in PEOPLE.find(session)}
    people.update({old: people.get(new, old) for old, new in renames.items() if old not in people})
    return people


def _shown(value: object) -> str:
    if value is None or value == "":
        return ""
    if isinstance(value, dict):
        return ", ".join("%s %s" % (k.replace("_", " "), v or "-") for k, v in value.items())
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


# What a line is about, by the entity of the journal; a new entity enters here
OBJECTS: Dict[str, Callable[[str, journal.Entry, Mapping[str, str]], str]] = {
    "person": lambda key, entry, people: people.get(key, key),
    "session": lambda key, entry, people: "",
    "journal": lambda key, entry, people: "",
    "logs": lambda key, entry, people: key,  # the file of the journal downloaded
    "file": lambda key, entry, people: key,  # the name of a file loaded
    # The entries of the business (lots 4 to 12): their key, or the name they carry
    "contract": lambda key, entry, people: key,
    "exercise": lambda key, entry, people: key,
    "budget_line": lambda key, entry, people: key,
    "service": lambda key, entry, people: key,
    "recertification": lambda key, entry, people: str(entry.details.get("name") or key),
    "field": lambda key, entry, people: _label_of(entry.details) or key,
    "review": lambda key, entry, people: str(entry.details.get("of") or key),
    "document": lambda key, entry, people: str(entry.details.get("title") or entry.details.get("of") or key),
}


def _label_of(d: Mapping[str, Any]) -> str:
    label = d.get("label")
    return str(label[-1] if isinstance(label, list) and label else label or "")


Details = Mapping[str, Any]


def _said_refused(d: Details) -> List[str]:
    return [", ".join(str(d[k]) for k in ("received", "email") if d.get(k))]


DETAILED = ("file",)
BUSINESS = tuple(a for key in ("contracts", "budget", "catalogue", "fields", "documents") for a in TOPICS[key][1])
QUIET = ("reason", "mail_link", "before", "after", "name", "title", "of")  # said elsewhere on the line, or a link


def _change(name: str, value: Any) -> str:
    """A value changed, "volume 100 -> 120"; any other value as it is."""
    label = name.replace("_", " ")
    if isinstance(value, list) and len(value) == 2 and all(isinstance(v, list) for v in value):  # two lists: before, after
        return "%s %s -> %s" % (label, ", ".join(map(_shown, value[0])) or "-", ", ".join(map(_shown, value[1])) or "-")
    if isinstance(value, list) and len(value) == 2 and not any(isinstance(v, (list, dict)) for v in value):
        return "%s %s -> %s" % (label, _shown(value[0]) or "-", _shown(value[1]) or "-")
    if isinstance(value, list):
        return "%s %s" % (label, ", ".join(_shown(v) for v in value))
    return "%s %s" % (label, _shown(value))


def _said_business(d: Details) -> List[str]:
    """What an entry of the business says (lots 4 to 12): the values changed, who asked and the action done."""
    out: List[str] = []
    for key, value in d.items():
        if key in QUIET or value is None or value == "" or value == {}:
            continue
        if key == "changed" and isinstance(value, dict):
            out += [_change(k, v) for k, v in value.items()]
        elif key == "requested_by":
            out.append("asked by %s" % value)
        elif key == "action":
            out.append(str(value))
        else:
            out.append(_change(key, value))
    return out


# What the note of a line says besides the reason, by action; a new action with something to say enters here
NOTES: Dict[str, Callable[[Details], List[str]]] = {
    "session.refused": _said_refused,
    "data.withdraw": lambda d: ["%s withdrawn, %s still due" % (d.get("withdrawn", 0), d.get("left", 0))],  # lot 94
}


def _note(entry: journal.Entry) -> str:
    d = entry.details
    if entry.action == "journal.check":
        return ("intact, %s line(s) sealed" % d.get("sealed", 0)) if d.get("intact") else ("altered: %s" % d.get("reason"))
    pieces: List[str] = [str(d["reason"])] if d.get("reason") else []
    if d.get("origin") == "sso" and entry.action == "person.login":
        pieces.append("found by the SSO")
    elif d.get("origin"):
        pieces.append("from %s" % d["origin"])
    said = NOTES.get(entry.action) or (_said_business if entry.action in BUSINESS else None)
    if said is not None:
        pieces += said(d)
    if entry.entity in DETAILED:  # the files loaded: every detail written, in its words
        pieces += ["%s %s" % (k.replace("_", " "), _shown(v)) for k, v in d.items() if k != "reason" and _shown(v)]
    return " - ".join(p for p in pieces if p)


def _line(entry: journal.Entry, people: Mapping[str, str]) -> Line:
    told = OBJECTS.get(entry.entity)
    obj = told(entry.entity_id, entry, people) if told is not None else entry.entity_id
    d = entry.details
    if entry.action == "session.view_as":  # written as the person arrived; read as the one who handed over
        who = people.get(str(d.get("from") or ""), str(d.get("from") or entry.actor))
        signed_in = str(d.get("signed_in") or "")  # with the SSO, the technical administrator who did it
        note = "signed in through the SSO as %s" % people.get(signed_in, signed_in) if signed_in and signed_in != d.get("from") else ""
        return Line(
            at=entry.at,
            who=who,
            verb="handed the workstation to",
            object=obj,
            before="",
            after="",
            note=note,
            on_behalf_of="",
            action=entry.action,
        )
    on_behalf = ", ".join(people.get(x.strip(), x.strip()) for x in entry.on_behalf_of.split(",") if x.strip())
    return Line(
        at=entry.at,
        who=people.get(entry.actor, "the application" if entry.actor == "cli" else entry.actor),
        verb=VERBS.get(entry.action, entry.action),
        object=obj,
        before=_shown(d.get("before")),
        after=_shown(d.get("after")),
        note=_note(entry),
        on_behalf_of=on_behalf,
        action=entry.action,
    )


def read(
    session: Work,
    *,
    topic: str = "",
    actor: str = "",
    search: str = "",
    automatic: bool = False,
    action: str = "",
    entity: str = "",
    limit: int = 500,
) -> List[Line]:
    """The lines a person reads, the most recent first."""
    wanted: Tuple[str, ...] = TOPICS[topic][1] if topic in TOPICS else ()
    renames = _renames(session)
    actors: Set[str] = {actor} | {old for old, new in renames.items() if new == actor} if actor else set()
    # The topic and the automatic lines are left to the query; only the search and a person who had several logins are
    # sorted out here, over more lines than the screen shows.
    raw = journal.read(
        session,
        entity=entity,
        actor=actor if len(actors) == 1 else "",
        action=action,
        actions=wanted,
        excluded=() if automatic or action else AUTOMATIC,
        limit=5000 if (search or len(actors) > 1) else limit,
    )
    people = _people(session, renames)
    out: List[Line] = []
    needle = search.strip().lower()
    for entry in raw:
        if actors and entry.actor not in actors:  # the person under their login of today and those they had
            continue
        line = _line(entry, people)
        if needle and needle not in (" ".join((line.object, line.who, line.note, entry.entity_id))).lower():
            continue
        out.append(line)
        if len(out) >= limit:
            break
    return out


def topic_labels() -> Mapping[str, str]:
    return {key: label for key, (label, _) in TOPICS.items()}
