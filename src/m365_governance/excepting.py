"""Which failures an organisation has accepted, for how long, and on what record.

    assessment + exception register -> exception review

WHAT AN EXCEPTION IS NOT. It is not a pass, and nothing here changes an
outcome. A failure with an exception in force is still a failure; the review
says it is excepted beside it, and the assessment it was read from is not
touched. A layer that turned an accepted failure into a pass would be a second
authority on what the rule decided, and the second authority is the thing this
programme spends its effort removing.

WHAT IT COVERS. A failure, and only a failure. `unknown` is a question the
evidence could not answer, and accepting it would accept something nobody
established; a pass needs nothing. An exception that names a result that is not
a failure is reported as `not-failing`, with the outcome, so a register that
has outlived its reason says so.

WHAT IT IS MATCHED ON. The rule, the version of the rule it was approved
against, and the resource by its three identifying fields, exactly. Never a
pattern: an exception over every site would be a profile, and a profile chooses
which rules run, not which failures count. Never the evidence: an exception is
an organisation's decision about a finding, and the review cannot say whether
the failure it was written for is the failure that is there now.

WHEN IT IS MEASURED. At the assessment's own time, unless the operator names
another moment, and never at the clock. The same assessment and register give
the same review a month later, which is the property that lets a review be
checked by somebody who was not there.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from . import assessment as assessment_module
from . import identity, registry
from .loader import DocumentError, load_json, load_yaml


class Refused(ValueError):
    """The inputs cannot support a review, and saying why is the answer."""


REGISTER = "exception-register"
REVIEW = "exception-review"

FINDING_STATES = (
    "excepted",
    "not-excepted",
    "expired",
    "rule-version-moved",
    "not-yet-approved",
)
EXCEPTION_STATES = (
    "applied",
    "expired",
    "rule-version-moved",
    "not-yet-approved",
    "not-failing",
    "unmatched",
)

NOT_ESTABLISHED = [
    "whether a justification is still true: the register records what was "
    "written when the exception was approved, and nothing here reads it again",
    "who approved an exception, and whether they could: the register names "
    "them, and nothing here verifies the name or the authority",
    "whether an excepted failure is the failure the exception was written for: "
    "an exception is matched on the rule, its version and the resource, never "
    "on the evidence the failure was decided from",
    "anything about an outcome that is not a failure: an exception never "
    "covers a result that was not established, and a pass needs none",
]


def moment(text: Any) -> datetime | None:
    """A register's date or moment, as a moment in UTC, or None.

    A date alone is the start of that day in UTC, so an exception that
    `expires_at: "2027-03-01"` no longer applies on that day. Read the earlier
    way rather than the later one: an end that is ambiguous ends sooner.
    """
    if not isinstance(text, str) or not text:
        return None
    try:
        if len(text) == 10:
            day = date.fromisoformat(text)
            return datetime(day.year, day.month, day.day, tzinfo=UTC)
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC)


def _stamp(at: datetime) -> str:
    return at.strftime("%Y-%m-%dT%H:%M:%SZ")


def _written_as_dates(node: Any, path: str = "") -> list[str]:
    """Where YAML read a value as a date, which JSON cannot carry as one."""
    found = []
    if isinstance(node, dict):
        for key, value in node.items():
            found += _written_as_dates(value, f"{path}/{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found += _written_as_dates(value, f"{path}/{index}")
    elif isinstance(node, (date, datetime)):
        found.append(path or "<root>")
    return found


def load_register(path: Path) -> dict:
    """A register, checked against its contract and against itself.

    YAML or JSON, by suffix. Refused, never repaired: a register is the record
    of a decision, and a reader that quietly reinterpreted one would be
    deciding for the organisation that wrote it.
    """
    path = Path(path)
    try:
        data = load_json(path) if path.suffix.lower() == ".json" else load_yaml(path)
    except DocumentError as refusal:
        raise Refused(str(refusal)) from refusal

    dated = _written_as_dates(data)
    if dated:
        raise Refused(
            f"{path}: {', '.join(dated)} written as a YAML date rather than as "
            'text. Quote it ("2027-03-01"), so the register says exactly what '
            "was written and nothing is converted on the way in."
        )

    check(data, str(path))
    return data


def check(register: dict, where: str = "the register") -> None:
    """A register against its contract and against itself, or a refusal.

    Called on every register a review reads, loaded from a file or not, so no
    path into a review skips what the file path is held to.
    """
    expected = registry.contract(REGISTER)
    if register.get("$schema") != expected:
        raise Refused(f"{where}: not an exception register. It must declare {expected}")
    from .validator import _registry

    problems = _registry().problems(register)
    if problems:
        raise Refused(f"{where}: {problems[0]}")

    seen_ids: set[str] = set()
    seen_findings: dict[tuple, str] = {}
    for exception in register["exceptions"]:
        name = exception["id"]
        if name in seen_ids:
            raise Refused(f"{where}: two exceptions are called {name}")
        seen_ids.add(name)

        key = (exception["rule"], identity.key(exception["resource"]))
        if key in seen_findings:
            raise Refused(
                f"{where}: {seen_findings[key]} and {name} both name "
                f"{exception['rule']} on {identity.readable(exception['resource'])}. "
                "One failure has one exception: renew it by changing the one "
                "entry, and keep its history where the register is kept."
            )
        seen_findings[key] = name

        approved = moment(exception["approved_at"])
        expires = moment(exception["expires_at"])
        if approved is None or expires is None:
            raise Refused(
                f"{where}: {name} has a date that is not a calendar date or a "
                "moment with its offset"
            )
        if expires <= approved:
            raise Refused(
                f"{where}: {name} expires at {exception['expires_at']}, which is "
                f"not after it was approved at {exception['approved_at']}"
            )


def digest(register: dict) -> str:
    """The register's identity: its parsed content, canonically, not its bytes.

    Over the content so that the same register written in YAML and in JSON is
    one register, and a comment or a reflowed line is not a different decision.
    """
    canonical = json.dumps(register, sort_keys=True, separators=(",", ":"))
    return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _results(document: dict) -> list[dict]:
    """Every rule result in the assessment, in the order it holds them."""
    found = []
    for run in document["canonical"]["run_set"]["runs"]:
        for result in run.get("results") or []:
            found.append(result)
    return found


def review(document: dict, register: dict, at: str | None = None) -> dict:
    """Which of this assessment's failures the register covers at one moment.

    `document` must verify: a review of an assessment whose content no longer
    matches its own digest would be a review of something nobody can name.
    """
    check(register)
    problems = assessment_module.verify(document)
    if problems:
        raise Refused(
            f"the assessment does not verify ({problems[0]}), so what it "
            "describes is not what it says it describes"
        )
    side = assessment_module.reference(document)

    if at is None:
        measured = moment(side["created_at"])
        source = "assessment"
        if measured is None:
            raise Refused(
                f"the assessment's created_at, {side['created_at']!r}, is not a "
                "moment, and the review is measured from it"
            )
    else:
        measured = moment(at)
        source = "operator"
        if measured is None:
            raise Refused(
                f"--at {at!r} is not a calendar date or a moment with its offset"
            )

    by_finding: dict[tuple, dict] = {
        (e["rule"], identity.key(e["resource"])): e for e in register["exceptions"]
    }
    results = _results(document)
    by_result: dict[tuple, dict] = {}
    for result in results:
        by_result.setdefault(
            (result["rule_id"], identity.key(result["resource"])), result
        )

    def standing(exception: dict, result: dict) -> tuple[str, str]:
        """Whether an exception that names a failure covers it, and why."""
        if exception["rule_version"] != result["rule_version"]:
            # No direction is claimed. The reason used to say the approval was
            # of the earlier meaning, and an approval of a later version than
            # the one that failed (an older assessment reviewed against a
            # current register) was told the opposite of what it was.
            return (
                "rule-version-moved",
                f"approved against version {exception['rule_version']} of "
                f"{result['rule_id']}, and the failure is from version "
                f"{result['rule_version']}: a version moves when the rule's "
                "meaning does, and an approval of one meaning does not carry "
                "to another",
            )
        if moment(exception["approved_at"]) > measured:
            return (
                "not-yet-approved",
                f"approved at {exception['approved_at']}, after the moment the "
                f"review is measured at ({_stamp(measured)})",
            )
        if moment(exception["expires_at"]) <= measured:
            return (
                "expired",
                f"expired at {exception['expires_at']}, at or before the moment "
                f"the review is measured at ({_stamp(measured)})",
            )
        return (
            "excepted",
            f"excepted by {exception['id']} until {exception['expires_at']}: "
            f"{exception['justification']}",
        )

    findings = []
    seen: set[tuple] = set()
    for result in results:
        if result.get("outcome") != "fail":
            continue
        key = (result["rule_id"], identity.key(result["resource"]))
        if key in seen:
            continue
        seen.add(key)
        exception = by_finding.get(key)
        if exception is None:
            disposition, because = (
                "not-excepted",
                "no exception in the register names this rule and resource",
            )
        else:
            disposition, because = standing(exception, result)
        findings.append(
            {
                "rule_id": result["rule_id"],
                "rule_version": result["rule_version"],
                "title": result.get("title") or "",
                "severity": result.get("severity") or "",
                "resource": identity.ref(result["resource"]),
                "disposition": disposition,
                "exception": exception["id"] if exception else None,
                "expires_at": exception["expires_at"] if exception else None,
                "because": because,
            }
        )

    exceptions = []
    for exception in register["exceptions"]:
        key = (exception["rule"], identity.key(exception["resource"]))
        result = by_result.get(key)
        if result is None:
            disposition, because, outcome = (
                "unmatched",
                "the assessment has no result for this rule on this resource: "
                "the rule was not evaluated there, or the resource is not in "
                "the evidence",
                None,
            )
        elif result.get("outcome") != "fail":
            outcome = result.get("outcome")
            disposition, because = (
                "not-failing",
                f"the result is {outcome}, not a failure"
                + (
                    ": nothing to except"
                    if outcome in ("pass", "not-applicable")
                    else ": an exception never covers a result that was not established"
                ),
            )
        else:
            outcome = "fail"
            disposition, because = standing(exception, result)
            if disposition == "excepted":
                disposition = "applied"
        exceptions.append(
            {
                "id": exception["id"],
                "rule": exception["rule"],
                "rule_version": exception["rule_version"],
                "resource": identity.ref(exception["resource"]),
                "disposition": disposition,
                "outcome": outcome,
                "because": because,
            }
        )

    return {
        "$schema": registry.contract(REVIEW),
        "assessment": side,
        "register": {
            "digest": digest(register),
            "exceptions": len(register["exceptions"]),
        },
        "at": {"moment": _stamp(measured), "from": source},
        "findings": findings,
        "exceptions": exceptions,
        "counts": {
            "findings": {
                state: sum(1 for f in findings if f["disposition"] == state)
                for state in FINDING_STATES
            },
            "exceptions": {
                state: sum(1 for e in exceptions if e["disposition"] == state)
                for state in EXCEPTION_STATES
            },
        },
        "not_established": list(NOT_ESTABLISHED),
    }


def uncovered(result: dict) -> int:
    """How many failures no exception covers at the moment: what a gate reads."""
    return sum(1 for f in result["findings"] if f["disposition"] != "excepted")


def _where(resource: dict) -> str:
    return identity.readable(resource)


def as_text(result: dict) -> str:
    side = result["assessment"]
    at = result["at"]
    counts = result["counts"]
    lines = [
        f"Exceptions over assessment {side['assessment_id'][:16]}",
        f"  created       {side['created_at']}",
        f"  register      {result['register']['exceptions']} exceptions, "
        f"{result['register']['digest'][:23]}",
        f"  measured at   {at['moment']} "
        + (
            "(the assessment's own time)"
            if at["from"] == "assessment"
            else "(given with --at)"
        ),
        "",
        f"FAILURES        {len(result['findings'])}",
    ]
    for state in FINDING_STATES:
        if counts["findings"][state]:
            lines.append(f"  {state:<20} {counts['findings'][state]}")
    for finding in result["findings"]:
        lines.append("")
        lines.append(
            f"  {finding['disposition']:<20} {finding['rule_id']} "
            f"{finding['rule_version']}  {_where(finding['resource'])}"
        )
        lines.append(f"  {'':<20} {finding['because']}")
    lines += ["", f"EXCEPTIONS      {len(result['exceptions'])}"]
    for state in EXCEPTION_STATES:
        if counts["exceptions"][state]:
            lines.append(f"  {state:<20} {counts['exceptions'][state]}")
    for exception in result["exceptions"]:
        lines.append("")
        lines.append(
            f"  {exception['disposition']:<20} {exception['id']}  "
            f"{exception['rule']} on {_where(exception['resource'])}"
        )
        lines.append(f"  {'':<20} {exception['because']}")
    lines += ["", "Not established:"]
    lines += [f"  - {line}" for line in result["not_established"]]
    return "\n".join(lines) + "\n"


def _cell(text: Any) -> str:
    return str(text if text is not None else "").replace("|", "\\|").replace("\n", " ")


def as_markdown(result: dict) -> str:
    side = result["assessment"]
    at = result["at"]
    lines = [
        "# Exception review",
        "",
        f"Assessment `{side['assessment_id']}`, created {side['created_at']}. "
        f"Register `{result['register']['digest']}`, "
        f"{result['register']['exceptions']} exceptions. Measured at "
        f"{at['moment']}, "
        + (
            "the assessment's own time."
            if at["from"] == "assessment"
            else "a moment given with `--at`."
        ),
        "",
        "An exception never changes an outcome: every row below is a failure, "
        "and the disposition says whether an exception in force covers it.",
        "",
        "## Failures",
        "",
        "| Disposition | Rule | Version | Resource | Exception | Because |",
        "|---|---|---|---|---|---|",
    ]
    for finding in result["findings"]:
        lines.append(
            f"| {finding['disposition']} | {finding['rule_id']} | "
            f"{finding['rule_version']} | {_cell(_where(finding['resource']))} | "
            f"{_cell(finding['exception'] or '')} | {_cell(finding['because'])} |"
        )
    lines += [
        "",
        "## Exceptions",
        "",
        "| Disposition | Exception | Rule | Resource | Outcome | Because |",
        "|---|---|---|---|---|---|",
    ]
    for exception in result["exceptions"]:
        lines.append(
            f"| {exception['disposition']} | {exception['id']} | "
            f"{exception['rule']} | {_cell(_where(exception['resource']))} | "
            f"{_cell(exception['outcome'] or '')} | {_cell(exception['because'])} |"
        )
    lines += ["", "## Not established", ""]
    lines += [f"- {line}" for line in result["not_established"]]
    return "\n".join(lines) + "\n"
