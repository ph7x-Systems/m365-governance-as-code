#!/usr/bin/env python3
"""Settle every Graph claim in the register against the service's own schema.

A REFERENCE PAGE AND A SCHEMA ANSWER DIFFERENT QUESTIONS. The page says what an
endpoint is for and which permission reads it; only `$metadata` says whether the
thing exists in the version being claimed. `evidence-surfaces.json` ranks the
machine-readable contract above the prose, and this is that rank applied to the
one file where a wrong API version is most expensive: the register that decides
what gets built next. A row recorded as `v1.0` that turns out to be beta is a
dependency somebody would otherwise discover after writing the collector.

NO TENANT, NO IDENTITY, NO CONSENT. Both metadata documents are served
anonymously and describe the service, not any tenant. Nothing here authenticates,
and nothing here may be extended to a call that does.

A RULE THAT COMPARES AN ENUMERATION IS A GRAPH CLAIM TOO. `ENTRA-METHOD-003`
failed on `premigration`, the spelling the property's reference page gives, and
the service serializes the member the schema declares, `preMigration`. The rule
could never fail on a tenant that had not migrated, and every test passed,
because the fixture had been written from the same page. So every string a
Graph rule compares with a property the service declares as an enumeration is
put to that enumeration here as well.

OFFLINE IS `not established`, NEVER A PASS. If the documents cannot be fetched
the check says so and exits non-zero on `--check`. A verification that quietly
succeeds when it could not run is worse than no verification, because the row
keeps its claim and gains a tick.
"""

from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
REGISTER = ROOT / "src" / "m365_governance" / "data" / "candidate-surfaces.json"
RULES = ROOT / "src" / "m365_governance" / "data" / "rules"
METADATA = "https://graph.microsoft.com/{version}/$metadata"
VERSIONS = ("v1.0", "beta")


class Unreachable(Exception):
    """The schema could not be read, so nothing was established either way."""


def metadata(version: str, timeout: int) -> str:
    try:
        address = METADATA.format(version=version)
        with urllib.request.urlopen(address, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise Unreachable(f"{version}: {exc}") from exc


def rows(register: dict) -> list[dict]:
    return [s for s in register["surfaces"] if s.get("schema_name")]


def check(surface: dict, schemas: dict[str, str]) -> tuple[bool, str]:
    """Is the surface where the register says it is, and only there?

    `Name="x"` rather than a path: the metadata declares entity types, singletons
    and navigation properties by name, and a name absent from a document cannot
    be reached by any path in that version.
    """
    needle = f'Name="{surface["schema_name"]}"'
    found = [v for v in VERSIONS if needle in schemas[v]]
    claimed = surface["schema_check"]["present_in"]
    if found == claimed:
        return True, ", ".join(found)
    if not found:
        return False, "in neither v1.0 nor beta"
    return False, f"recorded as {', '.join(claimed)} and found in {', '.join(found)}"


def graph_fields() -> dict[tuple[str, str], str]:
    """`(workload, family.fact)` -> the Graph property a collector copied it from.

    Read from the slices themselves, every one the command line can run, so a
    slice added tomorrow is checked without being added here. A slice whose
    fields are not grouped by area writes them under a family its map does not
    name, so its facts are known by name alone, as `*.fact`.
    """
    sys.path.insert(0, str(ROOT / "src"))
    from m365_governance import cli, graph_slice

    fields = {}
    for module in cli.GRAPH_SLICES.values():
        workload = module.ORIGIN.workload
        declared = getattr(module, "ADDRESSABLE", {})
        if all(isinstance(prop, str) for prop in declared.values()):
            for fact, prop in declared.items():
                fields[(workload, f"*.{fact}")] = prop
            continue
        for area, facts in declared.items():
            family = graph_slice.key(area.split(":", 1)[0])
            for fact, prop in facts.items():
                fields[(workload, f"{family}.{fact}")] = prop
    return fields


def enumerations(schema: str) -> dict[str, list[str]]:
    """Every enumeration the schema declares, with its members as serialized."""
    return {
        found.group(1): re.findall(r'<Member Name="([^"]+)"', found.group(2))
        for found in re.finditer(
            r'<EnumType Name="([^"]+)"[^>]*>(.*?)</EnumType>', schema, re.S
        )
    }


def property_types(schema: str) -> dict[str, set[str]]:
    """Every type a property of that name is declared with, on any type."""
    out: dict[str, set[str]] = {}
    for name, kind in re.findall(r'<Property Name="([^"]+)"\s+Type="([^"]+)"', schema):
        bare = kind.removeprefix("Collection(").removesuffix(")")
        out.setdefault(name, set()).add(bare.removeprefix("graph."))
    return out


def copied_from(rule: dict, fields: dict[tuple[str, str], str]) -> str | None:
    """The Graph property the fact a rule compares was copied from, if it was."""
    path = rule["condition"]["evidence"]
    return fields.get((rule["service"], path)) or fields.get(
        (rule["service"], "*." + path.split(".", 1)[-1])
    )


def compared_values(
    rules: list[dict], fields: dict[tuple[str, str], str], schema: str
) -> list[tuple[bool, str, str]]:
    """Each string a Graph rule compares with an enumeration, put to it.

    A property is found by its name, because a rule addresses a fact and the
    fact records the property it was copied from, not the type that declares
    it. A name declared with several enumerations is checked against all of
    them: that can let a value of the wrong one through, and it cannot let
    through a value that no enumeration of that name declares, which is the
    defect this exists for. A property that is not an enumeration compares
    strings with strings and is left alone.
    """
    enums = enumerations(schema)
    types = property_types(schema)
    out = []
    for rule in rules:
        prop = copied_from(rule, fields)
        value = rule["condition"].get("value")
        strings = [
            v
            for v in (value if isinstance(value, list) else [value])
            if isinstance(v, str)
        ]
        candidates = {t: enums[t] for t in types.get(prop or "", ()) if t in enums}
        if not strings or not candidates:
            continue
        for wanted in strings:
            holding = sorted(
                t for t, members in candidates.items() if wanted in members
            )
            if holding:
                out.append(
                    (True, rule["id"], f"{prop} = {wanted} ({', '.join(holding)})")
                )
                continue
            near = sorted(
                {
                    member
                    for members in candidates.values()
                    for member in members
                    if member.lower() == wanted.lower()
                }
            )
            hint = f"; the schema declares {', '.join(near)}" if near else ""
            out.append(
                (
                    False,
                    rule["id"],
                    f"{prop} = {wanted} is a member of none of "
                    f"{', '.join(sorted(candidates))}{hint}",
                )
            )
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument(
        "--check",
        action="store_true",
        help="exit non-zero when a row disagrees with the schema, "
        "or when the schema could not be read at all",
    )
    ap.add_argument("--timeout", type=int, default=60)
    args = ap.parse_args()

    register = json.loads(REGISTER.read_text())
    try:
        schemas = {v: metadata(v, args.timeout) for v in VERSIONS}
    except Unreachable as exc:
        print(f"not established -- the Graph schema could not be read ({exc}).")
        print("No row was verified and none was refuted.")
        return 1 if args.check else 0

    bad = 0
    for surface in rows(register):
        ok, detail = check(surface, schemas)
        mark = "✓" if ok else "✗"
        print(f"  {mark} {surface['id']:<44} {detail}")
        bad += not ok
    print()
    print(
        f"{len(rows(register))} recorded Graph surfaces, "
        f"{bad} disagreeing with the schema"
    )

    sys.path.insert(0, str(ROOT / "src"))
    from m365_governance.loader import load_rules

    rules = [loaded.data for loaded in load_rules(RULES)]
    fields = graph_fields()
    values = compared_values(rules, fields, schemas["v1.0"])
    wrong = 0
    print()
    for ok, rule_id, detail in values:
        print(f"  {'✓' if ok else '✗'} {rule_id:<44} {detail}")
        wrong += not ok
    # SAID, NOT LEFT TO BE ASSUMED. A fact the collector derived -- a count, a
    # flattened method state -- was never a property, so no schema declares
    # what it may hold, and a reader of `0 not declared` should not take this
    # as having looked at those rules.
    graph = {workload for workload, _ in fields}
    derived = sorted(
        r["id"]
        for r in rules
        if r["service"] in graph and copied_from(r, fields) is None
    )
    print()
    print(
        f"{len(values)} values compared with a Graph enumeration, "
        f"{wrong} not declared by it. Not checked, because each compares a fact "
        f"the collector derived rather than copied: {', '.join(derived) or 'none'}."
    )
    return 1 if ((bad or wrong) and args.check) else 0


if __name__ == "__main__":
    sys.exit(main())
