"""Exceptions: which failures an organisation accepted, without changing one.

The review is held to four things. It never changes an outcome. It covers a
failure and only a failure. It is matched on the rule, the version approved and
the resource, exactly. And it is measured at the assessment's own time, so the
same two documents give the same answer whenever they are read.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import yaml

from m365_governance import assessment as assessment_module
from m365_governance import excepting, registry
from m365_governance.cli import main
from m365_governance.resources import packaged
from m365_governance.validator import _registry

FIXTURES = packaged("fixtures")
ASSESSMENT = FIXTURES / "assessment" / "classification.json"
REGISTER = FIXTURES / "exceptions" / "classification.yaml"
SITE = {
    "workload": "sharepoint",
    "type": "site",
    "native_id": "contoso,site,group-unlabelled",
}


def _assessment() -> dict:
    return json.loads(ASSESSMENT.read_text(encoding="utf-8"))


def _register(*exceptions: dict) -> dict:
    return {
        "$schema": registry.contract("exception-register"),
        "exceptions": list(exceptions),
    }


def _exception(name: str, rule: str, **changes) -> dict:
    entry = {
        "id": name,
        "rule": rule,
        "rule_version": "1.0",
        "resource": dict(SITE),
        "justification": "accepted for the test",
        "approved_by": "Head of Information Governance",
        "approved_at": "2026-08-01",
        "expires_at": "2026-12-01",
    }
    entry.update(changes)
    return entry


def _held(result: dict) -> dict:
    """Every review is validated against the contract it declares."""
    assert result["$schema"] == registry.contract("exception-review")
    assert _registry().problems(json.loads(json.dumps(result))) == []
    return result


def _by(rows: list[dict], key: str, value: str) -> dict:
    return next(row for row in rows if row[key] == value)


def test_the_packaged_register_reaches_four_answers():
    result = _held(excepting.review(_assessment(), excepting.load_register(REGISTER)))

    findings = {f["rule_id"]: f["disposition"] for f in result["findings"]}
    assert findings == {"SPO-CLASS-001": "excepted", "SPO-CLASS-003": "expired"}
    exceptions = {e["id"]: e["disposition"] for e in result["exceptions"]}
    assert exceptions == {
        "EXC-001": "applied",
        "EXC-002": "expired",
        "EXC-003": "not-failing",
        "EXC-004": "unmatched",
    }
    assert result["at"] == {"moment": "2026-08-08T18:00:00Z", "from": "assessment"}
    assert result["counts"]["findings"]["excepted"] == 1
    assert result["counts"]["exceptions"]["unmatched"] == 1
    assert excepting.uncovered(result) == 1


def test_an_exception_never_changes_an_outcome():
    """A failure with an exception in force is still a failure, and the
    assessment it was read from is not touched."""
    document = _assessment()
    before = copy.deepcopy(document)

    result = excepting.review(document, excepting.load_register(REGISTER))

    assert document == before
    assert assessment_module.verify(document) == []
    excepted = _by(result["findings"], "rule_id", "SPO-CLASS-001")
    assert excepted["disposition"] == "excepted"
    assert "outcome" not in excepted, "a finding row is a failure; it has no other"
    assert set(result["counts"]["findings"]) == set(excepting.FINDING_STATES)


def test_a_result_that_was_not_established_is_never_excepted():
    """`unknown` is a question the evidence could not answer. Accepting it would
    accept something nobody established."""
    document = json.loads(
        (FIXTURES / "assessment" / "three-resources.json").read_text(encoding="utf-8")
    )
    unknown = _exception(
        "EXC-U",
        "SPO-LIST-002",
        resource={
            "workload": "sharepoint",
            "type": "list",
            "native_id": "contoso,list,documents-c",
        },
    )

    result = _held(excepting.review(document, _register(unknown)))

    assert result["findings"] == []
    row = result["exceptions"][0]
    assert row["disposition"] == "not-failing"
    assert row["outcome"] == "unknown"
    assert "never covers a result that was not established" in row["because"]


def test_the_review_is_measured_at_the_assessment_and_never_at_the_clock():
    register = excepting.load_register(REGISTER)
    first = excepting.review(_assessment(), register)
    second = excepting.review(_assessment(), register)
    assert first == second

    earlier = _held(excepting.review(_assessment(), register, at="2026-07-15"))
    assert earlier["at"] == {"moment": "2026-07-15T00:00:00Z", "from": "operator"}
    findings = {f["rule_id"]: f["disposition"] for f in earlier["findings"]}
    # EXC-001 was approved on 1 August, so on 15 July it did not exist yet;
    # EXC-002 ran from June to August, so it covered its failure then.
    assert findings == {
        "SPO-CLASS-001": "not-yet-approved",
        "SPO-CLASS-003": "excepted",
    }


def test_a_date_alone_ends_at_the_start_of_that_day():
    register = _register(_exception("EXC-D", "SPO-CLASS-001", expires_at="2026-08-08"))
    result = excepting.review(_assessment(), register)
    assert _by(result["findings"], "rule_id", "SPO-CLASS-001")["disposition"] == (
        "expired"
    )
    later = _register(_exception("EXC-D", "SPO-CLASS-001", expires_at="2026-08-09"))
    assert (
        _by(
            excepting.review(_assessment(), later)["findings"],
            "rule_id",
            "SPO-CLASS-001",
        )["disposition"]
        == "excepted"
    )


def test_an_approval_of_one_rule_version_does_not_carry_to_the_next():
    """A version moves when the rule's meaning does."""
    register = _register(_exception("EXC-V", "SPO-CLASS-001", rule_version="2.0"))
    result = _held(excepting.review(_assessment(), register))
    finding = _by(result["findings"], "rule_id", "SPO-CLASS-001")
    assert finding["disposition"] == "rule-version-moved"
    assert finding["exception"] == "EXC-V"
    assert result["exceptions"][0]["disposition"] == "rule-version-moved"
    # The approval here is of the later version, so a reason that called it the
    # earlier meaning, as it did whichever way the version had moved, was
    # wrong (observed against a tenant on 2026-12-26). It names both versions
    # and claims no direction.
    assert finding["because"] == (
        "approved against version 2.0 of SPO-CLASS-001, and the failure is "
        "from version 1.0: a version moves when the rule's meaning does, and "
        "an approval of one meaning does not carry to another"
    )


def test_an_exception_names_one_resource_exactly():
    elsewhere = dict(SITE, native_id="contoso,site,group-labelled")
    other_workload = dict(SITE, workload="teams")
    register = _register(
        _exception("EXC-A", "SPO-CLASS-001", resource=elsewhere),
        _exception("EXC-B", "SPO-CLASS-003", resource=other_workload),
    )
    result = excepting.review(_assessment(), register)
    assert {f["disposition"] for f in result["findings"]} == {"not-excepted"}
    assert {e["disposition"] for e in result["exceptions"]} == {"unmatched"}


def test_one_register_in_yaml_and_in_json_has_one_digest(tmp_path):
    loaded = excepting.load_register(REGISTER)
    as_json = tmp_path / "register.json"
    as_json.write_text(json.dumps(loaded), encoding="utf-8")
    assert excepting.digest(excepting.load_register(as_json)) == excepting.digest(
        loaded
    )


# --- refusals -------------------------------------------------------------------


def _write(tmp_path: Path, register: dict, name: str = "register.yaml") -> Path:
    path = tmp_path / name
    path.write_text(yaml.safe_dump(register, sort_keys=False), encoding="utf-8")
    return path


def test_a_date_written_as_a_yaml_date_is_refused_by_name(tmp_path):
    path = tmp_path / "register.yaml"
    path.write_text(
        REGISTER.read_text(encoding="utf-8").replace(
            'expires_at: "2026-12-01"', "expires_at: 2026-12-01"
        ),
        encoding="utf-8",
    )
    with pytest.raises(excepting.Refused, match="written as a YAML date"):
        excepting.load_register(path)


@pytest.mark.parametrize(
    ("register", "says"),
    [
        (
            _register(
                _exception("EXC-1", "SPO-CLASS-001"),
                _exception("EXC-1", "SPO-CLASS-003"),
            ),
            "two exceptions are called EXC-1",
        ),
        (
            _register(
                _exception("EXC-1", "SPO-CLASS-001"),
                _exception("EXC-2", "SPO-CLASS-001"),
            ),
            "both name SPO-CLASS-001",
        ),
        (
            _register(_exception("EXC-1", "SPO-CLASS-001", expires_at="2026-08-01")),
            "not after it was approved",
        ),
        (
            _register(_exception("EXC-1", "SPO-CLASS-001", approved_at="2026-13-01")),
            "not a calendar date",
        ),
        (
            {"$schema": "https://example.test/other", "exceptions": []},
            "not an exception register",
        ),
        (
            _register(
                {
                    k: v
                    for k, v in _exception("EXC-1", "SPO-CLASS-001").items()
                    if k != "expires_at"
                }
            ),
            "expires_at",
        ),
        (
            _register(_exception("EXC-1", "SPO-CLASS-001", rule_version="1")),
            "rule_version",
        ),
    ],
)
def test_a_register_that_cannot_be_read_as_decided_is_refused(tmp_path, register, says):
    with pytest.raises(excepting.Refused, match=says):
        excepting.load_register(_write(tmp_path, register))


def test_an_assessment_that_does_not_verify_is_refused():
    tampered = _assessment()
    tampered["canonical"]["run_set"]["runs"][0]["results"][0]["outcome"] = "pass"
    with pytest.raises(excepting.Refused, match="does not verify"):
        excepting.review(tampered, excepting.load_register(REGISTER))


def test_a_moment_that_is_not_one_is_refused():
    with pytest.raises(excepting.Refused, match="--at"):
        excepting.review(_assessment(), excepting.load_register(REGISTER), at="soon")


# --- the command ---------------------------------------------------------------


def test_the_command_exits_1_while_a_failure_is_uncovered(capsys, tmp_path):
    out = tmp_path / "review.json"
    code = main(
        [
            "governance",
            "exceptions",
            "--assessment",
            str(ASSESSMENT),
            "--register",
            str(REGISTER),
            "--out",
            str(out),
        ]
    )
    assert code == 1
    text = capsys.readouterr().out
    assert "excepted             SPO-CLASS-001" in text
    assert "Not established:" in text
    _held(json.loads(out.read_text(encoding="utf-8")))


def test_the_command_exits_0_when_every_failure_is_covered(capsys, tmp_path):
    register = _write(
        tmp_path,
        _register(
            _exception("EXC-1", "SPO-CLASS-001"),
            _exception("EXC-2", "SPO-CLASS-003"),
        ),
    )
    code = main(
        [
            "exceptions",
            "--assessment",
            str(ASSESSMENT),
            "--register",
            str(register),
            "--format",
            "json",
        ]
    )
    assert code == 0
    result = _held(json.loads(capsys.readouterr().out))
    assert result["counts"]["findings"]["excepted"] == 2


def test_the_command_writes_markdown_that_says_no_outcome_changed(capsys):
    code = main(
        [
            "governance",
            "exceptions",
            "--assessment",
            str(ASSESSMENT),
            "--register",
            str(REGISTER),
            "--format",
            "md",
        ]
    )
    assert code == 1
    text = capsys.readouterr().out
    assert text.startswith("# Exception review")
    assert "An exception never changes an outcome" in text
    assert "| excepted | SPO-CLASS-001 |" in text


@pytest.mark.parametrize(
    "arguments",
    [
        ["--assessment", "missing.json", "--register", str(REGISTER)],
        ["--assessment", str(ASSESSMENT), "--register", "missing.yaml"],
        ["--assessment", str(REGISTER), "--register", str(REGISTER)],
        ["--assessment", str(ASSESSMENT), "--register", str(REGISTER), "--at", "never"],
    ],
)
def test_the_command_refuses_with_2(capsys, arguments):
    assert main(["governance", "exceptions", *arguments]) == 2
    assert "refusing to review" in capsys.readouterr().err


def test_the_review_reaches_no_tenant(capsys, monkeypatch):
    """Two files in, one document out. Anything that opened a connection here
    would be a review that depends on when and from where it was made."""
    import socket

    def refuse(*_args, **_kwargs):
        raise AssertionError("the review tried to open a connection")

    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)
    assert (
        main(
            [
                "governance",
                "exceptions",
                "--assessment",
                str(ASSESSMENT),
                "--register",
                str(REGISTER),
            ]
        )
        == 1
    )


def test_the_register_the_documentation_shows_is_one_the_engine_accepts(tmp_path):
    """An example in the documentation is read as a promise about what the
    command accepts. Held here, it cannot drift from the contract it names."""
    text = (Path(__file__).resolve().parents[1] / "docs" / "CLI.md").read_text(
        encoding="utf-8"
    )
    section = text.split("\n## Exceptions\n", 1)[1].split("\n## ", 1)[0]
    shown = section.split("```yaml\n", 1)[1].split("```", 1)[0]
    path = tmp_path / "documented.yaml"
    path.write_text(shown, encoding="utf-8")

    register = excepting.load_register(path)
    assert register["$schema"] == registry.contract("exception-register")
    result = excepting.review(_assessment(), register)
    assert [e["disposition"] for e in result["exceptions"]] == ["applied"]
