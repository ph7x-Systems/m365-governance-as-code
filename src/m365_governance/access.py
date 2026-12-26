"""What each kind of sign-in needs, per collection, read from one record.

ONE LIST DESCRIBED TWO IDENTITIES. Every collection carried a single list of
permissions, and a collection is run either by a person signing in or by an
application holding a certificate, which need different things: a person holds
delegated permissions and, where a source names one, a role, and an application holds
application permissions and, for Exchange Online, a role group of its own. So
the list was right for one of them at best. For seven SharePoint collections
it was SharePoint's `Sites.Read.All`, which PnP declares among an
application's alternatives for every read of one of them, for some reads of
three and for none of the other three; which nobody signing in was ever asked
for; and under which alone an application found no administrator for a site a
person's sign-in saw administered.

`data/access.json` holds one cell per collection and kind, with the sources
that establish it and what they leave open. This module reads it, refuses a
record that breaks its own vocabulary, and adds the two things the record does
not carry because they belong to somebody else: which runs of each kind the
proof registry holds, and the application a person signs in through, which
the collection declares.
"""

from __future__ import annotations

import copy
import json
import re
from functools import cache
from pathlib import Path
from typing import Any

from . import live_proof
from .collecting import SLICES, Slice

RECORD = Path(__file__).parent / "data" / "access.json"

KINDS = ("delegated", "application")

#: How much of a cell a source settles.
REQUIREMENTS = ("documented", "partly-documented", "not-established", "not-supported")

#: The resources a permission is granted on. Named in full, because SharePoint
#: and Microsoft Graph publish permissions under the same names, and granting
#: Microsoft Graph's `Sites.FullControl.All` to an application that calls the
#: SharePoint admin API grants it nothing that API reads.
RESOURCES = (
    "Microsoft Graph",
    "Office 365 SharePoint Online",
    "Office 365 Exchange Online",
)

_PERMISSION = re.compile(rf"^({'|'.join(map(re.escape, RESOURCES))}): (\S+)$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CELL = ("requirement", "permissions", "roles", "sources", "gap")
_LISTS = ("permissions", "roles", "sources")

#: Where a person's sign-in goes when the collection names no application of
#: its own.
REGISTRATION = "the application registration `--client-id` names"


class Invalid(ValueError):
    """The access record breaks its own vocabulary, and is not published."""


def problems(document: Any) -> list[str]:
    """Everything wrong with an access record, or nothing."""
    if not isinstance(document, dict):
        return ["the record is not an object"]
    out: list[str] = []
    if not isinstance(document.get("checked"), str) or not _DATE.match(
        document["checked"]
    ):
        out.append("`checked` is not a date")
    collections = document.get("collections")
    if not isinstance(collections, dict):
        return [*out, "`collections` is not an object"]
    for name in sorted(set(SLICES) - set(collections)):
        out.append(f"{name}: no cell for this collection")
    for name in sorted(set(collections) - set(SLICES)):
        out.append(f"{name}: no collection of that name")
    for name, kinds in sorted(collections.items()):
        if not isinstance(kinds, dict) or sorted(kinds) != sorted(KINDS):
            out.append(f"{name}: needs exactly {' and '.join(KINDS)}")
            continue
        for kind in KINDS:
            out += [
                f"{name} {kind}: {problem}"
                for problem in _cell_problems(kinds[kind], kind, SLICES.get(name))
            ]
    return out


def _cell_problems(cell: Any, kind: str, chosen: Slice | None) -> list[str]:
    if not isinstance(cell, dict) or sorted(cell) != sorted(_CELL):
        return [f"needs exactly {', '.join(_CELL)}"]
    out = []
    requirement = cell["requirement"]
    if not isinstance(requirement, str) or requirement not in REQUIREMENTS:
        out.append(f"`{requirement}` is not one of {', '.join(REQUIREMENTS)}")
    held: dict[str, list[str]] = {}
    for field in _LISTS:
        values = cell[field]
        # A STRING IS ITERABLE, AND READ AS A LIST IT IS ITS LETTERS. Each list
        # is held to being one, of text, before anything is read out of it.
        if not isinstance(values, list) or not all(
            isinstance(value, str) and value for value in values
        ):
            out.append(f"`{field}` is not a list of text")
            values = []
        held[field] = values
    permissions, roles, sources = (held[field] for field in _LISTS)
    gap = cell["gap"]
    for permission in permissions:
        if not _PERMISSION.match(permission):
            out.append(f"`{permission}` is not `RESOURCE: PERMISSION`")
    for field, values in (
        ("permissions", permissions),
        ("roles", roles),
        ("sources", sources),
    ):
        if len(set(values)) != len(values):
            out.append(f"{field} repeats an entry")
    for source in sources:
        if not source.startswith("https://"):
            out.append(f"source `{source}` is not an https address")
    if not isinstance(gap, str):
        out.append("`gap` is not text")
        gap = ""
    if requirement in ("documented", "partly-documented"):
        # A requirement somebody documented has a source and says something.
        if not sources:
            out.append(f"`{requirement}` names no source")
        if not permissions and not roles:
            out.append(f"`{requirement}` names no permission and no role")
    if requirement == "partly-documented" and not gap:
        out.append("`partly-documented` says nothing about the rest")
    if requirement in ("not-established", "not-supported"):
        # AN ADMITTED GAP IS NOT A GUESS WITH A LABEL ON IT. A permission
        # listed under `not-established` is one somebody would grant.
        if permissions or roles:
            out.append(f"`{requirement}` names a permission or a role")
        if not gap:
            out.append(f"`{requirement}` does not say why")
    unsupported = (
        kind == "application" and chosen is not None and not chosen.takes_certificate
    )
    if unsupported and requirement != "not-supported":
        out.append(
            "the collection takes no certificate, so this engine makes no "
            "application sign-in for it"
        )
    if requirement == "not-supported" and not unsupported:
        out.append("`not-supported` for a sign-in this engine makes")
    return out


@cache
def _record() -> dict[str, Any]:
    document = json.loads(RECORD.read_text(encoding="utf-8"))
    found = problems(document)
    if found:
        # FAIL CLOSED. A manifest published from a record that breaks its own
        # rules would publish the break.
        raise Invalid("data/access.json: " + "; ".join(found))
    return document


def checked() -> str:
    """The day the sources were read."""
    return str(_record()["checked"])


def cell(collection: str, kind: str) -> dict[str, Any]:
    """One collection's cell for one kind of sign-in, as the record holds it.

    A copy. The record is read once and kept, so a reader that changed what it
    was handed would change it for every later reader in the process."""
    if kind not in KINDS:
        raise KeyError(f"{kind} is not one of {', '.join(KINDS)}")
    return copy.deepcopy(_record()["collections"][collection][kind])


def names(found: dict[str, Any]) -> list[str]:
    """A cell's permissions without their resource, in the record's order."""
    return [_PERMISSION.match(p).group(2) for p in found["permissions"]]


def kind_of(identity: str) -> str | None:
    """`delegated` or `application`, from a proof record's `identity_kind`.

    Every record the registry holds starts with one or the other, and a test
    holds it there: a record that fitted neither would be a run whose sign-in
    nobody could place."""
    if identity.startswith("delegated"):
        return "delegated"
    if identity.startswith("application"):
        return "application"
    return None


def observed(collection: str, kind: str) -> list[dict[str, str]]:
    """The runs of one kind whose reads the proof registry records as made.

    DERIVED, NEVER WRITTEN BESIDE THE RECORD, and narrower than it looks: a
    run of a kind says the reads completed under that sign-in, not that the
    cell lists what it held. No record of a run that read names every grant
    and the role its sign-in held. A run
    taken without authorization for its connection step says so here as well,
    because the breach travels with the observation rather than beside it."""
    out = []
    for record in sorted(
        live_proof.records(collection), key=lambda r: str(r.get("observed_at", ""))
    ):
        if kind_of(str(record.get("identity_kind", ""))) != kind:
            continue
        if (record.get("stages") or {}).get("acquisition") != "proven":
            continue
        entry = {"observed_at": str(record.get("observed_at", ""))}
        if record.get("authorization"):
            entry["authorization"] = str(record["authorization"]).split(";")[0]
        out.append(entry)
    return out


def signs_in_through(chosen: Slice) -> str:
    """The application a person signs in through for one collection."""
    return chosen.delegated_through or REGISTRATION


def published(collection: str) -> dict[str, Any]:
    """The capability manifest's `access` for one collection."""
    chosen = SLICES[collection]
    return {
        "checked": checked(),
        "delegated": {
            **cell(collection, "delegated"),
            "signs_in_through": signs_in_through(chosen),
            "observed": observed(collection, "delegated"),
        },
        "application": {
            **cell(collection, "application"),
            "observed": observed(collection, "application"),
        },
    }


def flat(collection: str) -> list[str]:
    """The manifest's single list of permissions, meaning what it always meant.

    LEAST PRIVILEGE, AS A SOURCE ESTABLISHES IT, FOR THE COLLECTION. One list
    can say that only where every kind of sign-in this engine makes for the
    collection is documented, and with the same permissions on the same
    resource; it then names them without the resource, in the record's order.
    Anywhere else no single list is that, and merging the kinds would publish a
    list no sign-in holds, so the answer is `not-established`, which is what
    the field has always said where no source settles it. `access` says what
    each kind needs."""
    made = [
        found
        for found in (cell(collection, kind) for kind in KINDS)
        if found["requirement"] != "not-supported"
    ]
    if not made or any(found["requirement"] != "documented" for found in made):
        return ["not-established"]
    if len({frozenset(found["permissions"]) for found in made}) != 1:
        return ["not-established"]
    return names(made[0])


def summary(found: dict[str, Any], *, requirement: bool = True) -> str:
    """One cell for a person reading a terminal, every value from the cell.

    The resource stays beside its permissions, grouped, and the roles are
    joined with `or` because the record holds them as alternatives. A reader
    that prints the requirement beside it asks for the cell without it."""
    settled = found["requirement"]
    if settled in ("not-established", "not-supported"):
        return settled if requirement else ""
    grouped: dict[str, list[str]] = {}
    for permission in found["permissions"]:
        resource, name = _PERMISSION.match(permission).groups()
        grouped.setdefault(resource, []).append(name)
    parts = [f"{resource} {', '.join(held)}" for resource, held in grouped.items()]
    if found["roles"]:
        parts.append("as " + ", or ".join(found["roles"]))
    text = "; ".join(parts)
    if requirement and settled == "partly-documented":
        return f"{text} ({settled})"
    return text
