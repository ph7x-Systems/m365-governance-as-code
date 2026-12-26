"""Reports.

A report shows its work. Every finding carries what kind of claim it is, the
evidence it was derived from, and what it does not establish.

`unknown` and `not-applicable` are never aggregated as passes. A rule that
never applied established nothing, and a rule that could not decide is the
absence of an answer.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from . import attention
from . import identity as identity_module
from .results import Outcome, Run, RunSet

#: The order a report groups its findings in — DERIVED, never written here.
#:
#: This was a hand-written list, and a consumer surface held a different one:
#: `pass` came before `not-applicable` there, and an engine error was nowhere
#: in it at all. Two surfaces of one product, each internally consistent,
#: disagreeing about what a reader should see first. Neither was wrong on its
#: own terms, which is what made it invisible.
#:
#: Ties keep the enumeration's own order, so the sequence is stable across runs
#: rather than depending on how a dictionary happened to iterate.
_OUTCOMES = list(Outcome)
_ORDER = sorted(
    Outcome,
    key=lambda o: (attention.rank_of_outcome(o.value), _OUTCOMES.index(o)),
)

#: Outcomes that describe something going wrong with the evidence or the
#: engine rather than with the tenant. Every assessment has passes, failures,
#: unknowns and rules that did not apply, so those rows are the shape of the
#: document and are printed at zero. `Invalid evidence 0` and `Error 0` say
#: only that nothing broke, which is the ordinary case, and two rows of the
#: ordinary case sit in the middle of the table a reader is scanning.
_ONLY_WHEN_THEY_HAPPEN = frozenset({Outcome.INVALID_EVIDENCE, Outcome.ERROR})

_LABEL = {
    Outcome.PASS: "Pass",
    Outcome.FAIL: "Fail",
    Outcome.UNKNOWN: "Unknown",
    Outcome.NOT_APPLICABLE: "Not applicable",
    Outcome.INVALID_EVIDENCE: "Invalid evidence",
    Outcome.ERROR: "Error",
}

_BASIS_GLOSS = {
    "requirement": "the product enforces this",
    "documented-limit": "a boundary the product imposes",
    "documented-guidance": (
        "Microsoft recommends this; the product permits the alternative"
    ),
    "convention": "widely held practice, not documented as a rule",
    # Named rather than implied. A report is read by somebody who did not
    # write it, and "our position" does not say whose — beside four bases
    # that are Microsoft's, an unattributed one reads as theirs.
    "opinion": "pH7x's own position, and no vendor's",
}


def _resource_label(resource) -> str:
    """A resource as a reader names it: its type, then its id in code.

    The comparison keeps the resource as the record it was evaluated against,
    and the report printed that record as a Python dictionary. The JSON
    rendering still carries the whole record; this is only how it reads.
    """
    if isinstance(resource, dict):
        native = resource.get("native_id")
        if native:
            kind = resource.get("type")
            return f"{kind} `{native}`" if kind else f"`{native}`"
        return "`" + ", ".join(f"{k}={v}" for k, v in sorted(resource.items())) + "`"
    return f"`{resource}`"


def to_json(run: Run) -> str:
    return json.dumps(run.to_dict(), indent=2, ensure_ascii=False) + "\n"


def to_markdown(run: Run) -> str:
    lines: list[str] = []
    resource = run.resource
    name = identity_module.label(resource)

    lines.append(f"# Governance report: {name}")
    lines.append("")
    # THE IDENTITY, WHICH HAS NOT BEEN CALLED `id` SINCE EVIDENCE 3.0.0.
    # Identity is structured -- workload, type, native_id -- and was
    # deliberately never collapsed into a parsed string. This line read
    # `resource["id"]`, a key no evidence document has carried since then, so
    # the fallback fired every time: every markdown report printed `<unknown>`
    # in its second line, beside a title that had the display name in it all
    # along.
    #
    # Printed, never parsed. `native_id` may be a URL, a GUID or a path full of
    # colons, and identity.py is explicit that nothing anywhere reads inside it.
    lines.append(
        f"- Resource: `{resource.get('native_id', '<unknown>')}` "
        f"({resource.get('type', '?')})"
    )
    lines.extend(_provenance_lines(run))
    lines.extend(_coverage_lines(run))
    lines.append("")
    # Before the counts, because what needs a person is the question somebody
    # opens a governance report with, and a table of six numbers does not
    # answer it.
    lines.extend(_attention_lines(run))
    lines.extend(_summary_lines(run))
    lines.append("")

    for outcome in _ORDER:
        results = [r for r in run.results if r.outcome is outcome]
        if not results:
            continue
        lines.append(f"## {_LABEL[outcome]}")
        lines.append("")
        for result in results:
            lines.extend(_result_lines(result))
    return "\n".join(lines).rstrip() + "\n"


#: HOW A CLASSIFICATION IS SHOWN, and it exists because one word was doing two
#: jobs on one page. The classifier's `unknown` means the kind was never
#: established; the outcome `unknown` means a rule could not be decided. A
#: specimen read as a document, 2026-08-21, opened with `unknown  2` in the
#: breakdown and `Unknown  2` in the outcome table — different dimensions,
#: same word, four lines apart, and a caption two lines above trying to hold
#: them apart. A caption defending a rendering is the tell that the rendering
#: is wrong.
#:
#: THE CONTRACT VALUE IS CARRIED, not replaced. A presentation layer may
#: explain a contract value and must declare the translation so a reader can
#: recover what was published; renaming it silently is the redefinition this
#: programme exists to remove.
_KIND = {"unknown": "kind not established (`unknown`)"}


def _provenance_lines(run: Run) -> list[str]:
    prov = run.provenance
    if not prov:
        return []
    lines = [
        f"- Collected: {prov.get('collected_at', '?')} "
        f"by `{prov.get('collector', '?')}` "
        f"{prov.get('collector_version', '')}".rstrip(),
        f"- Source: {prov.get('source_system', '?')}"
        + (f" via {prov['source_api']}" if prov.get("source_api") else ""),
    ]
    if run.rule_source:
        lines.append(f"- Rules: {run.rule_source}")

    # WHICH TENANT, AND HOW THAT WAS ESTABLISHED. The directory id is null
    # throughout this engine, so the host carries the identity -- and today
    # that host is the address the caller asked for, verified by nothing. A
    # reader deciding whether this report is about the tenant they think it is
    # about was left to infer that, from a field that looks like a fact.
    #
    # Only the weak case is printed. `observed` needs no sentence: it is what a
    # reader already assumes, and a line saying so on every report would train
    # people to skip the line that matters.
    tenant = prov.get("tenant") or {}
    if tenant.get("how") == "requested":
        lines.append(
            f"- **Tenant: `{tenant.get('host', '?')}`, as requested.** The "
            f"address this collection was pointed at. Nothing read the "
            f"directory the session was operating in, so this is what was "
            f"asked for rather than what was observed."
        )

    # Keyed on acquisition, not on identity. They were one field, so this
    # warning was asking who observed the evidence in order to answer how it
    # got here — and an import that named its collecting identity lost the
    # warning entirely, which is the one case where it matters most.
    if prov.get("acquisition") == "imported":
        source = prov.get("import_source", {})
        lines.append(
            f"- **Evidence imported from {source.get('tool', 'another tool')}"
            + (f" {source['version']}" if source.get("version") else "")
            + ".** This assessment is based on imported evidence. Collection "
            "completeness cannot be verified by this engine."
        )
        detail = [
            f"exported {source['exported_at']}" if source.get("exported_at") else "",
            f"by {source['exported_by']}" if source.get("exported_by") else "",
        ]
        detail = ", ".join(part for part in detail if part)
        if detail:
            lines.append(f"- Export: {detail}")
        if source.get("detail"):
            lines.append(f"- {source['detail']}")
        stale = _export_gap(prov)
        if stale:
            lines.append(f"- **{stale}**")
    composed = _composed_from(run)
    if composed:
        lines.append(
            f"- **Composed from {len(composed)} evidence documents.** The "
            "collection line above describes the first. Each one, as the run "
            "records it:"
        )
        lines.extend(f"  - {_document_line(entry, '`')}" for entry in composed)
    # DISCLOSED WHETHER OR NOT THE EVIDENCE WAS IMPORTED. This sat on the
    # `elif` of the import branch, so imported evidence carried an import
    # notice and no identity at all -- and imported evidence is exactly where
    # the identity that produced it is least likely to be known.
    for disclosure in disclosures(_read_by(run)):
        lines.append(f"- **Identity: {disclosure.label}.** {disclosure.sentence}")
    scopes = ", ".join(prov.get("scopes", []))
    if scopes:
        # The run carries the first document's scopes and no other's.
        label = "Scopes of the first document" if composed else "Scopes"
        lines.append(f"- {label}: {scopes}")
    return lines


def _read_by(run: Run) -> list[dict]:
    """The provenance of every document behind one run, its own first.

    THE RUN'S PROVENANCE IS ITS FIRST DOCUMENT'S. Documents describing one
    resource are composed into one run, and the composition keeps the first
    one's provenance whole. Disclosing identity from that alone disclosed the
    identity of whichever file was read first: a site whose owners came from
    an application read beside a delegated one was reported as one person's
    view, and the other file order reported the reverse.

    The attribution table names the document behind every fact block, with its
    identity kind, and it is the record this reads. A document that recorded
    no identity is `not-established`, and is disclosed as that.
    """
    supplied = [a for a in (run.attribution or {}).values() if isinstance(a, dict)]
    return [run.provenance or {}, *supplied]


def _composed_from(run: Run) -> list[dict]:
    """Each document that supplied this run's facts, when there is more than one.

    One entry per document, by its digest, in the order they were read. Empty
    for a run read from one document, so that a report of one read says
    nothing it did not say before.
    """
    documents: dict[str, dict] = {}
    for entry in (run.attribution or {}).values():
        if isinstance(entry, dict) and entry.get("document"):
            documents.setdefault(entry["document"], entry)
    if len(documents) < 2:
        return []
    return sorted(
        documents.values(),
        key=lambda e: (str(e.get("collected_at", "")), e["document"]),
    )


def _document_line(entry: dict, mark: str) -> str:
    """One composed document: who read it, when, from what, and its digest."""
    parts = [
        f"{mark}{entry.get('collector', 'not-established')}{mark} at "
        f"{entry.get('collected_at', 'not-established')}",
        entry.get("identity_kind") or "identity not established",
    ]
    if entry.get("source_system"):
        parts.append(f"from {entry['source_system']}")
    return ", ".join(parts) + f" ({mark}{entry['document']}{mark})"


@dataclass(frozen=True)
class Disclosure:
    """What one identity kind means for what a report may be read as."""

    label: str
    sentence: str


#: EVERY IDENTITY KIND, DISCLOSED, AND THE TABLE IS THE ONLY PLACE IT IS
#: DECIDED.
#:
#: Four renderers each carried their own `if delegated` with their own
#: sentence, written at different times. `delegated` -- the NARROWER authority,
#: which sees what one person sees -- was disclosed in all four. `application`
#: -- which reads whatever the tenant granted the application, and is not
#: limited to any person's view -- was named in one of the four and silently
#: absent from the other three.
#:
#: A broader authority receiving less disclosure than a narrower one is the
#: defect, and it did not happen because anybody decided it. It happened
#: because each renderer decided separately, and the one written when only
#: delegated existed was never revisited.
#:
#: So the decision is here and the renderers format it. A kind absent from this
#: table cannot be quietly skipped: `disclosures` names it anyway, and a test
#: reads the published enum and fails if this table has fallen behind it.
IDENTITY = {
    "delegated": Disclosure(
        "Delegated",
        "This assessment reflects what the signed-in identity was permitted "
        "to read, which is what one person sees. Nothing here may be read as "
        "a tenant-wide statement.",
    ),
    "application": Disclosure(
        "Application",
        "This assessment reflects what the configured application was "
        "permitted to read, by tenant-granted application permissions. Its "
        "reach is not limited to what any one person can see.",
    ),
    "not-established": Disclosure(
        "Not established",
        "The evidence does not record which identity produced it, so what "
        "this assessment was able to reach is not known.",
    ),
}


def disclosures(provenances: list[dict]) -> list[Disclosure]:
    """Every identity kind present, each disclosed once.

    ALL OF THEM, AND NOT WHETHER ONE OF THEM IS DELEGATED. The run-set
    renderers asked `any(kind == "delegated")`, so a set holding one delegated
    run and nine application ones disclosed the delegated one and said nothing
    about the nine. A reader concluded the assessment was limited to what one
    person could see, when most of it was not.

    Evidence carrying no identity is `not-established` and is disclosed as
    that. Absent is not delegated, and it is not nothing: it is the one case
    where a reader cannot bound what was reached at all.
    """
    kinds = {(p or {}).get("identity_kind") or "not-established" for p in provenances}
    found = []
    for kind in sorted(kinds):
        found.append(
            IDENTITY.get(
                kind,
                Disclosure(
                    kind,
                    f"The evidence records an identity of `{kind}`, which this "
                    "version does not describe. What it was able to reach is "
                    "not established here.",
                ),
            )
        )
    return found


def _export_gap(prov: dict) -> str:
    """An export produced long after the scan that fed it.

    `collected_at` is when the facts were observed; `import_source.exported_at`
    is when the file was written. They are usually the same moment. When they
    are not, the report is older than it looks, and the person reading it is
    the last one able to notice.
    """
    from datetime import datetime

    source = prov.get("import_source", {})
    observed, exported = prov.get("collected_at"), source.get("exported_at")
    if not observed or not exported:
        return ""
    try:
        a = datetime.fromisoformat(observed.replace("Z", "+00:00"))
        b = datetime.fromisoformat(exported.replace("Z", "+00:00"))
    except ValueError:
        return ""
    days = (b - a).days
    if days < 1:
        return ""
    return (
        f"The facts are {days} days older than the export that carries them. "
        f"They were observed on {a.date()} and written out on {b.date()}."
    )


def _coverage_lines(run: Run) -> list[str]:
    unavailable = (run.coverage or {}).get("unavailable") or {}
    if not unavailable:
        return []
    lines = ["- **Not collected:**"]
    for block, info in sorted(unavailable.items()):
        lines.append(
            f"  - `{block}` — {info.get('state', '?')}: {info.get('detail', '')}"
        )
    return lines


#: Under the heading of every report over many documents that has one.
_NOT_COLLECTED = (
    "Asked for and not read. A rule over any of it answers `unknown`, or had "
    "nothing to run on, and neither is a pass."
)

#: How many resources a line names before it gives only their number.
_NAMED = 5


def _not_collected(runs: list[Run]) -> list[tuple[str, str, str, str, list[str]]]:
    """Every area the evidence says was asked for and not read, said once.

    THE REPORT OVER SEVERAL DOCUMENTS NEVER SAID IT. A report over one document
    lists what it could not read, and the report over many listed nothing: a
    refused directory policy read as three resources with nothing to look at,
    the refusal on none of its lines.

    ONCE PER REASON, AND NOT ONCE PER RESOURCE. A collection writes its coverage
    on every document it produces, so the resources of one directory read each
    carry the same refusal, and a site collection writes each site's own. One
    service, one area, one state and one reason are one line, naming the
    resources whose evidence records it.

    RESOURCES, AND NOT DOCUMENTS. A run is one resource, often composed from
    several documents, and its coverage is what they recorded together, so what
    a line can count is the resources. They are told apart by identity, never
    by name: two sites can share a title.
    """
    found: dict[tuple[str, str, str, str], dict[tuple, str]] = {}
    for run in runs:
        unavailable = (run.coverage or {}).get("unavailable") or {}
        workload = (run.resource or {}).get("workload") or "?"
        for area, info in unavailable.items():
            info = info or {}
            reason = (workload, area, info.get("state", "?"), info.get("detail", ""))
            found.setdefault(reason, {})[identity_module.key(run.resource)] = (
                identity_module.label(run.resource)
            )
    return [
        (*reason, sorted(names.values())) for reason, names in sorted(found.items())
    ]


def _recorded_for(names: list[str]) -> str:
    noun = "resource" if len(names) == 1 else "resources"
    if len(names) > _NAMED:
        return f"In the evidence of {len(names)} {noun}."
    return f"In the evidence of {len(names)} {noun}: {', '.join(names)}."


#: How each state reads at the top of a report. Wording only — WHICH state a
#: run is in is the engine's judgement, arriving on the document, and this maps
#: it to a sentence rather than working it out again.
_ATTENTION_LABEL = {
    "act": "Something here is outside what the vendor documents.",
    "review": "Nothing is outside a documented requirement. Some findings are "
    "worth weighing.",
    "observe": "Part of this could not be answered, so the report describes "
    "less than the resource.",
    "none": "Everything asked was read, and nothing failed.",
    "not-evaluated": "No judgement was formed here.",
}


def _attention_lines(run: Run) -> list[str]:
    """What the engine says needs a person, and why.

    THE SAME SENTENCE THE DESKTOP SURFACE SHOWS, from the same field. The two
    surfaces used to answer this separately — one decided from counts
    that `fail > 0` meant act, and the command line never asked the question at
    all — so a report and a window over one run could lead with different
    things and neither was wrong on its own terms.
    """
    judged = run.to_dict()["attention"]
    lines = [
        "## Attention",
        "",
        f"**{_ATTENTION_LABEL.get(judged['state'], judged['state'])}**",
        "",
    ]
    # The reasons, never a bare verdict.
    lines.extend(f"- {because}" for because in judged["because"])
    lines.append("")
    return lines


def _summary_lines(run: Run) -> list[str]:
    counts = run.counts()
    answered = counts[Outcome.PASS.value] + counts[Outcome.FAIL.value]
    total = len(run.results)
    lines = [
        "## Summary",
        "",
        f"{total} {'rule' if total == 1 else 'rules'} evaluated. "
        f"**{answered} produced an answer.**",
        "",
        "| Outcome | Count |",
        "|---|---|",
    ]
    for outcome in _ORDER:
        lines.append(f"| {_LABEL[outcome]} | {counts[outcome.value]} |")
    lines.append("")
    unresolved = counts[Outcome.UNKNOWN.value] + counts[Outcome.INVALID_EVIDENCE.value]
    if unresolved:
        lines.append(
            f"{unresolved} {'rule' if unresolved == 1 else 'rules'} could not be "
            f"decided. That is not compliance: "
            f"missing evidence is a fact about collection, not about the resource."
        )
    return lines


def _first_action(result) -> str:
    """The first practical step this result carries, or nothing.

    ONE OWNER, BECAUSE THE TWO RENDERERS HAD DISAGREED. `to_markdown` printed
    `What to do:` and `many_to_markdown` did not, and the second is the real
    path: `assess` always writes a run set, and `evaluate` writes one for any
    directory -- which is what a collection produces, and what `compose` exists
    to read. So an administrator received four failures and no first action,
    while a test rendering one file at a time saw the remediation and reported
    everything was fine.

    Only on a failure. An `unknown` has nothing to remediate: the fix is to
    collect again, and printing a rule's advice beside an outcome the evidence
    could not reach would be advice about a resource nobody has established
    anything about. A `not-applicable` has less than that.
    """
    if result.outcome is Outcome.FAIL and result.remediation:
        return result.remediation.strip()
    return ""


def _result_lines(result) -> list[str]:
    gloss = _BASIS_GLOSS.get(result.basis_type, "")
    lines = [
        f"### {result.rule_id} v{result.rule_version}",
        "",
        result.message,
        "",
        f"- Basis: **{result.basis_type}** — {gloss}"
        if gloss
        else f"- Basis: **{result.basis_type}**",
        f"- Severity: {result.severity}",
    ]
    if result.evidence_used:
        rendered = ", ".join(
            f"`{e.path}` = {e.describe()}" for e in result.evidence_used
        )
        lines.append(f"- Evidence: {rendered}")
    if result.message_degraded:
        lines.append(
            "- A value in this message was not collected. The outcome did not "
            "depend on it, the sentence does."
        )
    if result.outcome is Outcome.ERROR and result.engine_detail:
        lines.append(f"- Engine: {result.engine_detail}")
    for source in result.sources:
        lines.append(
            f"- Source: [{source['title']}]({source['url']}) "
            f"— checked {source['checked_at']}"
        )
    action = _first_action(result)
    if action:
        lines.append("")
        lines.append(f"**What to do:** {action}")
    if result.outcome is Outcome.PASS and result.limitation:
        lines.append("")
        lines.append(f"**This pass does not establish:** {result.limitation}")
    lines.append("")
    return lines


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

#: Nothing external is fetched. A governance report is read by people who are
#: not allowed to load a font from somebody else's server while looking at
#: their own tenant's inventory.
_CSS = """
:root{color-scheme:light dark}
*{box-sizing:border-box}
body{margin:0;padding:40px 20px;font:16px/1.6 ui-sans-serif,system-ui,sans-serif;
  background:#fff;color:#14151a}
main{max-width:820px;margin:0 auto}
h1{font-size:1.7rem;margin:0 0 6px;font-weight:650}
h2{font-size:1.15rem;margin:38px 0 4px;font-weight:650}
h3{font-size:1rem;margin:0 0 8px;font-weight:650}
.meta{color:#5b5f68;font-size:.9rem;margin:0 0 4px}
.warn{border-left:4px solid #14151a;padding:10px 14px;margin:16px 0;
  background:#f5f5f7;font-size:.94rem}
table{border-collapse:collapse;margin:14px 0;font-size:.94rem}
th,td{text-align:left;padding:6px 16px 6px 0;border-bottom:1px solid #e6e7ea}
.card{border:1px solid #dcdde1;border-radius:8px;padding:18px 20px;margin:14px 0}
.card.fail,.card.invalid-evidence,.card.error{border-left:4px solid #14151a}
.card.unknown{border-left:4px dashed #14151a}
.tag{display:inline-block;font-size:.72rem;letter-spacing:.09em;
  text-transform:uppercase;font-weight:700;color:#5b5f68;margin-right:10px}
.msg{margin:10px 0}
dl{margin:12px 0 0;font-size:.92rem}
dt{color:#5b5f68;float:left;width:9em;clear:left}
dd{margin:0 0 4px 9em}
.limit{margin-top:14px;padding-top:12px;border-top:1px solid #e6e7ea;
  font-size:.92rem;color:#3d4048}
code{font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:.88em}
a{color:inherit}
@media (prefers-color-scheme: dark){
  body{background:#101114;color:#e8e9ec}
  .meta,.tag,dt{color:#9aa0aa}
  .warn{background:#191a1e;border-color:#e8e9ec}
  th,td,.limit{border-color:#2a2c31}
  .card{border-color:#2a2c31}
  .card.fail,.card.invalid-evidence,.card.error,.card.unknown{border-left-color:#e8e9ec}
  .limit{color:#c3c6cc}
}
"""


def _esc(text: object) -> str:
    return (
        str(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def to_html(run: Run) -> str:
    """A self-contained page. No external requests, and no colour doing work.

    Colour is decoration here on purpose: the outcome is always spelled out in
    a word, so a printed page, a colour-blind reader and a screen reader all
    get the same report. An `unknown` that only differs from a `pass` by being
    a different shade is the green box under a new name.
    """
    resource = run.resource
    name = identity_module.label(resource)
    counts = run.counts()
    answered = counts[Outcome.PASS.value] + counts[Outcome.FAIL.value]
    total = len(run.results)

    parts: list[str] = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        f"<title>Governance report: {_esc(name)}</title>",
        f"<style>{_CSS}</style></head><body><main>",
        f"<h1>Governance report: {_esc(name)}</h1>",
        f'<p class="meta">{_esc(identity_module.readable(resource))} '
        f"({_esc(resource.get('type', '?'))})</p>",
    ]

    prov = run.provenance
    if prov:
        parts.append(
            f'<p class="meta">Collected {_esc(prov.get("collected_at", "?"))} '
            f"by {_esc(prov.get('collector', '?'))} "
            f"{_esc(prov.get('collector_version', ''))}, from "
            f"{_esc(prov.get('source_system', '?'))}.</p>"
        )
        composed = _composed_from(run)
        if composed:
            parts.append(
                f'<p class="meta">Composed from {len(composed)} evidence '
                "documents. The line above describes the first. Each one, as "
                "the run records it: "
                + "; ".join(_esc(_document_line(entry, "")) for entry in composed)
                + ".</p>"
            )
        if prov.get("acquisition") == "imported":
            source = prov.get("import_source", {})
            exported = ", ".join(
                part
                for part in (
                    f"exported {source['exported_at']}"
                    if source.get("exported_at")
                    else "",
                    f"by {source['exported_by']}" if source.get("exported_by") else "",
                )
                if part
            )
            parts.append(
                '<p class="warn"><strong>Evidence imported from '
                f"{_esc(source.get('tool', 'another tool'))}.</strong> This "
                "assessment is based on imported evidence. Collection "
                "completeness cannot be verified by this engine."
                + (f" ({_esc(exported)})" if exported else "")
                + "</p>"
            )
            gap = _export_gap(prov)
            if gap:
                parts.append(f'<p class="warn"><strong>{_esc(gap)}</strong></p>')
        for disclosure in disclosures(_read_by(run)):
            parts.append(
                f'<p class="warn"><strong>Identity: {_esc(disclosure.label)}.'
                f"</strong> {_esc(disclosure.sentence)}</p>"
            )

    unavailable = (run.coverage or {}).get("unavailable") or {}
    if unavailable:
        rows = "".join(
            f"<tr><td><code>{_esc(b)}</code></td><td>{_esc(i.get('state', '?'))}"
            f"</td><td>{_esc(i.get('detail', ''))}</td></tr>"
            for b, i in sorted(unavailable.items())
        )
        parts.append("<h2>Not collected</h2>")
        parts.append(
            f"<table><tr><th>Block</th><th>State</th><th>Why</th></tr>{rows}</table>"
        )

    parts.append("<h2>Summary</h2>")
    parts.append(
        f"<p>{total} {'rule' if total == 1 else 'rules'} evaluated. "
        f"<strong>{answered} produced an answer.</strong></p>"
    )
    parts.append(
        "<table><tr><th>Outcome</th><th>Count</th></tr>"
        + "".join(
            f"<tr><td>{_LABEL[o]}</td><td>{counts[o.value]}</td></tr>" for o in _ORDER
        )
        + "</table>"
    )
    unresolved = counts[Outcome.UNKNOWN.value] + counts[Outcome.INVALID_EVIDENCE.value]
    if unresolved:
        parts.append(
            f'<p class="warn">{unresolved} '
            f"{'rule' if unresolved == 1 else 'rules'} could not be decided. "
            "That is not compliance: missing evidence is a fact about "
            "collection, not about the resource.</p>"
        )

    for outcome in _ORDER:
        results = [r for r in run.results if r.outcome is outcome]
        if not results:
            continue
        parts.append(f"<h2>{_LABEL[outcome]}</h2>")
        for result in results:
            parts.append(_html_card(result, outcome))

    parts.append("</main></body></html>")
    return "\n".join(parts) + "\n"


def _html_card(result, outcome: Outcome) -> str:
    gloss = _BASIS_GLOSS.get(result.basis_type, "")
    rows = [
        f"<dt>Outcome</dt><dd><strong>{_LABEL[outcome]}</strong></dd>",
        f"<dt>Basis</dt><dd><strong>{_esc(result.basis_type)}</strong>"
        + (f" — {_esc(gloss)}" if gloss else "")
        + "</dd>",
        f"<dt>Severity</dt><dd>{_esc(result.severity)}</dd>",
    ]
    if result.evidence_used:
        rendered = ", ".join(
            f"<code>{_esc(e.path)}</code> = {_esc(e.describe())}"
            for e in result.evidence_used
        )
        rows.append(f"<dt>Evidence</dt><dd>{rendered}</dd>")
    for source in result.sources:
        rows.append(
            f'<dt>Source</dt><dd><a href="{_esc(source["url"])}">'
            f"{_esc(source['title'])}</a>, checked "
            f"{_esc(source['checked_at'])}</dd>"
        )

    extra = ""
    action = _first_action(result)
    if action:
        extra += f'<p class="limit"><strong>What to do:</strong> {_esc(action)}</p>'
    if outcome is Outcome.PASS and result.limitation:
        # On the pass, not behind a disclosure. A pass that hides what it does
        # not establish is the green box this project exists to remove.
        extra += (
            f'<p class="limit"><strong>This pass does not establish:'
            f"</strong> {_esc(result.limitation)}</p>"
        )
    if result.message_degraded:
        extra += (
            '<p class="limit">A value in this message was not collected. '
            "The outcome did not depend on it; the sentence does.</p>"
        )
    if outcome is Outcome.ERROR and result.engine_detail:
        extra += (
            f'<p class="limit">Engine: <code>{_esc(result.engine_detail)}</code></p>'
        )

    return (
        f'<div class="card {outcome.value}">'
        f'<h3><span class="tag">{_LABEL[outcome]}</span>'
        f"{_esc(result.rule_id)} v{_esc(result.rule_version)}</h3>"
        f'<p class="msg">{_esc(result.message)}</p>'
        f"<dl>{''.join(rows)}</dl>{extra}</div>"
    )


# ---------------------------------------------------------------------------
# Many documents at once
# ---------------------------------------------------------------------------


def _class_lines(runs: list[Run]) -> list[str]:
    """What was observed, by kind, and what a profile moved down the page.

    Set aside is not excluded. Every finding on a set-aside resource is still
    evaluated, still counted here, and still printed below. A profile that
    could drop a resource could hide a library holding 60,000 unique scopes
    because SharePoint happens to call it plumbing.
    """
    by_class: dict[str, int] = {}
    for run in runs:
        by_class[run.resource_class or "unclassified"] = (
            by_class.get(run.resource_class or "unclassified", 0) + 1
        )
    aside = [r for r in runs if r.set_aside]

    lines = [f"{len(runs)} {'resource' if len(runs) == 1 else 'resources'} observed"]
    # THE CLASS IS NOT AN OUTCOME, AND IT WAS PRINTED AS IF IT WERE.
    # `unknown` names a resource whose kind the classifier could not settle,
    # and it also names a rule that could not be decided. This block sat two
    # lines above an outcome table, unlabelled, so a real report opened with
    # `unknown  53` directly above `Unknown  0`. A reader has no way to know
    # those are different dimensions, and the first number they see is the
    # wrong one.
    #
    # AND WHEN EVERY RESOURCE IS `unknown` THERE IS NO BREAKDOWN TO PRINT.
    # Three lines, one of them a caveat explaining that a thing which says
    # nothing is not an outcome, to report that the classifier settled nothing.
    # The finding headings stopped repeating that constant; this is the same
    # constant, above them, costing three times as much.
    if by_class and set(by_class) - {"unknown", "unclassified"}:
        lines.append("  by kind of resource, which is not an outcome:")
        shown = {name: _KIND.get(name, name) for name in sorted(by_class)}
        # Width from the labels rather than a constant: one of them grew when
        # the translation was declared, and a fixed column would have run the
        # count into the word.
        width = max(len(label) for label in shown.values()) + 2
        for name, label in shown.items():
            lines.append(f"    {label:<{width}}{by_class[name]}")
    if aside:
        answered = sum(
            1 for r in aside for result in r.results if result.outcome.is_answer
        )
        lines.append(
            f"  set aside by profile: {len(aside)}, carrying {answered} answers. "
            f"Reported below, not removed."
        )
    return lines


def _needs_a_look(run) -> bool:
    """Whether this resource has anything a person has to read.

    IT ASKED "IS ANY RESULT NOT A PASS", AND THAT IS NOT THE SAME QUESTION.
    A `not-applicable` is not a finding: the rule did not speak about this
    resource, which is less to act on than a pass, and the report printed every
    one of them in full. Measured on a real tenant the day SPO-SITE-003 started
    answering `not-applicable` where it had answered `pass`: the same 53 sites
    went from one line, `53 resources, nothing but passes`, to 279 lines of the
    identical paragraph. Making a rule more honest made the document ten times
    worse.

    `attention` already owns this judgement and puts both outcomes in
    `settled`. Restating it here would make the report a second authority on
    what deserves reading, which is the thing that module exists to prevent.
    """
    return any(
        attention.STATE_OF_TIER[
            attention.TIERS[attention.rank_of_outcome(r.outcome.value)]
        ]
        != "none"
        for r in run.results
    )


def _all_settled(runs) -> str:
    """What to say when nothing in a group needs reading."""
    counted: dict[str, int] = {}
    for run in runs:
        for result in run.results:
            counted[result.outcome.value] = counted.get(result.outcome.value, 0) + 1
    detail = ", ".join(f"{n} {name}" for name, n in sorted(counted.items()))
    return f"{len(runs)} resources, nothing to read: {detail}."


#: A rule identifier as it appears inside a message, so a `not-applicable`
#: that hands the question to a neighbour can be recognised without the
#: renderer knowing the rule catalogue.
_NAMES_A_RULE = re.compile(r"\b[A-Z][A-Z0-9]{1,5}-[A-Z]+-\d{3}\b")


def _covered_by(result) -> str | None:
    """The rule a `not-applicable` hands the question to, when it names one.

    A NOT-APPLICABLE IS NOT A FINDING, AND IT WAS PRINTED LIKE ONE. On a real
    single-site report four of the nine printed lines were rules explaining
    that they had nothing to say, in full paragraphs, beside four that said
    what was wrong. A reader scanning for what to do read four `not this`.

    Some of them earn their line: SPO-CLASS-002 says the label question belongs
    to SPO-CLASS-001, and without it somebody wonders why a question they can
    see three rules for appears once. That is the whole of what those messages
    add here, so that is all this prints. The reasoning stays in the rule and
    in `explain`, which is where somebody asking goes.
    """
    if result.outcome is not Outcome.NOT_APPLICABLE:
        return None
    named = [
        name for name in _NAMES_A_RULE.findall(result.message) if name != result.rule_id
    ]
    return named[0] if named else None


def many_to_markdown(value: list[Run] | RunSet) -> str:
    """One report over many documents, with the set-aside ones at the end."""
    run_set = value if isinstance(value, RunSet) else RunSet(value)
    runs = run_set.runs
    if not runs:
        return "No evidence documents.\n"

    total = {o.value: 0 for o in Outcome}
    for run in runs:
        for key, value in run.counts().items():
            total[key] += value
    evaluated = sum(len(run.results) for run in runs)

    lines = ["# Governance report", ""]
    lines.extend(
        f"- {line}" if i == 0 else f"  {line.strip()}"
        for i, line in enumerate(_class_lines(runs))
    )
    lines.append("")

    coverage = run_set.run_coverage()
    expected = coverage.get("expected")
    if expected is None:
        lines.append(
            f"> **Run coverage: not established.** {coverage.get('detail', '')}"
        )
    else:
        lines.append(
            f"> **Run coverage:** {coverage.get('observed', len(runs))} of "
            f"{expected} expected resources are stored."
        )
    lines.append("")

    for disclosure in disclosures([p for run in runs for p in _read_by(run)]):
        lines.append(f"> **Identity: {disclosure.label}.** {disclosure.sentence}")
        lines.append("")

    not_collected = _not_collected(runs)
    if not_collected:
        lines.append("## Not collected")
        lines.append("")
        lines.append(_NOT_COLLECTED)
        lines.append("")
        for workload, area, state, detail, names in not_collected:
            lines.append(f"- `{workload}` · `{area}` — {state}: {_esc_md(detail)}")
            lines.append(f"  {_esc_md(_recorded_for(names))}")
        lines.append("")

    lines.append("## Summary")
    lines.append("")
    # WITHOUT `n produced an answer`, WHICH IS PASS PLUS FAIL, BOTH BELOW.
    # The evaluation count is not in the table and earns its line; the derived
    # one restated two rows of a table three lines further down.
    lines.append(
        f"{evaluated} rule evaluations across {len(runs)} "
        f"{'resource' if len(runs) == 1 else 'resources'}."
    )
    lines.append("")
    lines.append("| Outcome | Count |")
    lines.append("|---|---|")
    for outcome in _ORDER:
        if outcome in _ONLY_WHEN_THEY_HAPPEN and not total[outcome.value]:
            continue
        lines.append(f"| {_LABEL[outcome]} | {total[outcome.value]} |")
    lines.append("")

    unresolved = total[Outcome.UNKNOWN.value] + total[Outcome.INVALID_EVIDENCE.value]
    if unresolved:
        # WITHOUT THE COUNT, WHICH IS IN THE ROW DIRECTLY ABOVE. What this
        # sentence is for is the point it makes, not the number it repeats:
        # a reader who has just seen `Unknown 1` and reads `1 could not be
        # decided` has been told one thing twice and taught nothing.
        lines.append(
            "Undecided is not compliance: missing evidence is a fact about "
            "collection, not about the resource."
        )
        lines.append("")

    for heading, selected in (
        ("Findings", [r for r in runs if not r.set_aside]),
        ("Set aside by profile", [r for r in runs if r.set_aside]),
    ):
        interesting = [run for run in selected if _needs_a_look(run)]
        if not selected:
            continue
        lines.append(f"## {heading}")
        lines.append("")
        if heading.startswith("Set aside"):
            lines.append(
                "The profile moved these down the page. Nothing was removed, "
                "and a finding here counts the same as one above it."
            )
            lines.append("")
        if not interesting:
            lines.append(_all_settled(selected))
            lines.append("")
            continue
        for run in interesting:
            name = identity_module.label(run.resource)
            # `unknown` is the classifier saying it does not know, and printing
            # that on every heading of a site-only report fills a line
            # without ever varying.
            klass = (
                f" · kind: {run.resource_class}"
                if run.resource_class and run.resource_class != "unknown"
                else ""
            )
            lines.append(f"### {_esc_md(name)}{klass}")
            lines.append("")
            for result in run.results:
                if result.outcome is Outcome.PASS:
                    continue
                if result.outcome is Outcome.NOT_APPLICABLE:
                    covered = _covered_by(result)
                    if covered:
                        lines.append(
                            f"- **{_LABEL[result.outcome]}** · {result.rule_id} "
                            f"— covered by {covered}."
                        )
                    continue
                lines.append(
                    f"- **{_LABEL[result.outcome]}** · {result.rule_id} "
                    f"v{result.rule_version} · {result.basis_type}"
                )
                lines.append(f"  {result.message}")
                action = _first_action(result)
                if action:
                    lines.append(f"  **What to do:** {action}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def _esc_md(text: str) -> str:
    return str(text).replace("|", "\\|")


def many_to_json(value: list[Run] | RunSet) -> str:
    run_set = value if isinstance(value, RunSet) else RunSet(value)
    return json.dumps(run_set.to_dict(), indent=2, ensure_ascii=False) + "\n"


def many_to_html(value: list[Run] | RunSet) -> str:
    """The many-resource report as one self-contained page.

    It carries the same facts as the Markdown and JSON forms, because a report
    that said one thing on paper and another in the browser would be two
    reports. The run coverage line, the delegated warning, the counts and the
    per-resource findings are all here; colour still does no work, so a printed
    copy reads the same.
    """
    run_set = value if isinstance(value, RunSet) else RunSet(value)
    runs = run_set.runs

    total = run_set.counts()
    evaluated = sum(len(run.results) for run in runs)

    parts: list[str] = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        "<title>Governance report</title>",
        f"<style>{_CSS}</style></head><body><main>",
        "<h1>Governance report</h1>",
    ]

    if not runs:
        parts.append("<p>No evidence documents.</p>")
        parts.append("</main></body></html>")
        return "\n".join(parts) + "\n"

    by_class = run_set.by_class()
    noun = "resource" if len(runs) == 1 else "resources"
    if by_class and set(by_class) - {"unknown", "unclassified"}:
        observed = ", ".join(f"{by_class[name]} {name}" for name in sorted(by_class))
        parts.append(
            f'<p class="meta">{len(runs)} {noun} observed: {_esc(observed)}.</p>'
        )
    else:
        parts.append(f'<p class="meta">{len(runs)} {noun} observed.</p>')

    coverage = run_set.run_coverage()
    expected = coverage.get("expected")
    if expected is None:
        parts.append(
            '<p class="warn"><strong>Run coverage: not established.</strong> '
            f"{_esc(coverage.get('detail', ''))}</p>"
        )
    else:
        parts.append(
            f'<p class="warn"><strong>Run coverage:</strong> '
            f"{_esc(coverage.get('observed', len(runs)))} of {_esc(expected)} "
            "expected resources are stored.</p>"
        )

    for disclosure in disclosures([p for run in runs for p in _read_by(run)]):
        parts.append(
            f'<p class="warn"><strong>Identity: {_esc(disclosure.label)}.'
            f"</strong> {_esc(disclosure.sentence)}</p>"
        )

    not_collected = _not_collected(runs)
    if not_collected:
        rows = "".join(
            f"<tr><td><code>{_esc(workload)}</code></td><td><code>{_esc(area)}"
            f"</code></td><td>{_esc(state)}</td><td>{_esc(detail)}</td>"
            f"<td>{_esc(_recorded_for(names))}</td></tr>"
            for workload, area, state, detail, names in not_collected
        )
        parts.append("<h2>Not collected</h2>")
        parts.append(f'<p class="warn">{_esc(_NOT_COLLECTED)}</p>')
        parts.append(
            "<table><tr><th>Service</th><th>Block</th><th>State</th><th>Why</th>"
            f"<th>In the evidence of</th></tr>{rows}</table>"
        )

    parts.append("<h2>Summary</h2>")
    parts.append(f"<p>{evaluated} rule evaluations across {len(runs)} {noun}.</p>")
    parts.append(
        "<table><tr><th>Outcome</th><th>Count</th></tr>"
        + "".join(
            f"<tr><td>{_LABEL[o]}</td><td>{total[o.value]}</td></tr>"
            for o in _ORDER
            if not (o in _ONLY_WHEN_THEY_HAPPEN and not total[o.value])
        )
        + "</table>"
    )
    if total[Outcome.UNKNOWN.value] + total[Outcome.INVALID_EVIDENCE.value]:
        parts.append(
            '<p class="warn">Undecided is not compliance: missing evidence is '
            "a fact about collection, not about the resource.</p>"
        )

    for heading, selected in (
        ("Findings", [r for r in runs if not r.set_aside]),
        ("Set aside by profile", [r for r in runs if r.set_aside]),
    ):
        if not selected:
            continue
        parts.append(f"<h2>{heading}</h2>")
        if heading.startswith("Set aside"):
            parts.append(
                '<p class="warn">The profile moved these down the page. Nothing '
                "was removed, and a finding here counts the same as one above "
                "it.</p>"
            )
        interesting = [run for run in selected if _needs_a_look(run)]
        if not interesting:
            parts.append(f"<p>{_esc(_all_settled(selected))}</p>")
            continue
        for run in interesting:
            name = identity_module.label(run.resource)
            # `unknown` is the classifier saying it does not know, and printing
            # that on every heading of a site-only report fills a line
            # without ever varying.
            klass = (
                f" · kind: {run.resource_class}"
                if run.resource_class and run.resource_class != "unknown"
                else ""
            )
            parts.append(f"<h3>{_esc(name)}{_esc(klass)}</h3>")
            for result in run.results:
                if result.outcome is Outcome.PASS:
                    continue
                if result.outcome is Outcome.NOT_APPLICABLE:
                    # The same hand-off the Markdown prints, for the same
                    # reason. A card is the heaviest thing this page has, and
                    # a rule saying it has nothing to say does not earn one.
                    covered = _covered_by(result)
                    if covered:
                        parts.append(
                            f'<p class="meta"><strong>'
                            f"{_LABEL[result.outcome]}</strong> · "
                            f"{_esc(result.rule_id)} — covered by "
                            f"{_esc(covered)}.</p>"
                        )
                    continue
                parts.append(_html_card(result, result.outcome))

    parts.append("</main></body></html>")
    return "\n".join(parts) + "\n"


# ---------------------------------------------------------------------------
# a comparison, for a person
# ---------------------------------------------------------------------------


def comparison_to_markdown(document: dict) -> str:
    """One comparison, rendered.

    A projection and never a second opinion: every line here is read out of the
    document, including which changes there are and what each one means. If
    this rendering and the JSON ever disagreed, one of them would be computing
    something, and a reader would have no way to tell which.
    """
    before, after = document["before"], document["after"]
    diff = document["diff"]
    changes = diff["changes"]

    lines = [
        "# What changed",
        "",
        f"- Tenant: {before['tenant']['host']}",
        f"- Before: {before['created_at']}  `{before['assessment_id'][:12]}`",
        f"- After:  {after['created_at']}  `{after['assessment_id'][:12]}`",
        f"- Produced by: {diff['produced_by']}",
        "",
    ]

    if not changes:
        lines += [
            "Nothing changed. Every resource and rule that appears in one "
            "assessment appears in the other with the same outcome, the same "
            "rule version and the same evidence.",
            "",
        ]
        return "\n".join(lines)

    kinds = {"changed": [], "added": [], "removed": []}
    for change in changes:
        kinds[change["kind"]].append(change)

    lines += [f"{len(changes)} changes.", ""]

    for kind, heading in (
        ("changed", "Changed"),
        ("added", "Newly evaluated"),
        ("removed", "No longer evaluated"),
    ):
        if not kinds[kind]:
            continue
        lines += [f"## {heading}", ""]
        for change in kinds[kind]:
            movement = (
                f"{change['before']} → {change['after']}"
                if kind == "changed"
                else (change["after"] or change["before"])
            )
            lines.append(
                f"- **{change['rule']}** on "
                f"{_resource_label(change['resource'])}: {movement}"
            )
            if change.get("changes"):
                lines.append(f"  - observed to differ: {', '.join(change['changes'])}")
            state = change.get("attribution", {}).get("state")
            if state == "ambiguous":
                factors = ", ".join(change["attribution"]["factors"])
                lines.append(
                    f"  - **why is not established**: {factors} both moved, and "
                    "nothing here evaluated which one produced the outcome"
                )
            elif state == "not-evaluated":
                lines.append(
                    "  - **why is not established**: nobody evaluated causality"
                )
        lines.append("")

    lines += [
        "> **What this does not say.** These are observations about two "
        "recorded states. Which change produced which outcome is a separate "
        "question, and answering it needs the older evidence re-evaluated "
        "against the newer rule — which nothing here did.",
        "",
    ]
    return "\n".join(lines)
