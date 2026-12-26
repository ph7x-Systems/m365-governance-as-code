"""Discovering the collectors: what is listed, and what it may claim."""

import copy
import json
import re

import pytest

from m365_governance import capabilities, collecting, live_proof
from m365_governance.cli import _reached, main


def _listed(capsys):
    assert main(["collector", "list", "--format", "json"]) == 0
    return {c["name"]: c for c in json.loads(capsys.readouterr().out)}


def test_every_collector_is_listed_with_a_command_that_runs_it(capsys):
    listed = _listed(capsys)
    assert set(listed) == set(collecting.SLICES)
    assert listed["hubs"]["command"] == "m365g spo hub list"
    assert listed["groups"]["permissions"] == ["GroupMember.Read.All"]
    # One list for two kinds of sign-in names a permission only where both
    # are documented with it: a person's read of the guests is not.
    assert listed["guests"]["permissions"] == ["not-established"]
    # A permission nobody established is said to be that, never left empty.
    assert all(c["permissions"] for c in listed.values())


def test_tenant_verified_is_what_the_registry_holds_and_nothing_typed(
    capsys, forwarding_never_ran
):
    """THE COUNTER-CHECK. A collector is verified exactly when the proof
    registry derives a positive state for it; no list here says so."""
    listed = _listed(capsys)
    for name, entry in listed.items():
        state = live_proof.established_state(name)
        assert entry["live_validation_state"] == state, name
        assert entry["tenant_verified"] == (state in ("partial", "full"))
    assert listed["forwarding"]["tenant_verified"] is False


def test_removing_the_proof_removes_the_claim_from_the_listing(capsys, monkeypatch):
    kept = live_proof._registry()["records"]
    monkeypatch.setitem(
        live_proof._registry(),
        "records",
        [r for r in kept if r.get("collector") != "hubs"],
    )
    assert _listed(capsys)["hubs"]["tenant_verified"] is False


def test_a_collector_in_a_middle_state_is_said_in_words_and_not_verified(
    capsys, monkeypatch
):
    """The listing keyed its sentences on the registry's spelling and the
    manifest publishes another, so a collector that found nothing, or that only
    its transport had read, printed its bare state and was counted as verified.
    Neither has read a directory for what it covers."""
    kept = live_proof._registry()["records"]

    def as_state(name: str, state: str) -> dict:
        record = copy.deepcopy(next(r for r in kept if r.get("collector") == name))
        record["establishes"] = state
        return record

    monkeypatch.setitem(
        live_proof._registry(),
        "records",
        [r for r in kept if r.get("collector") not in ("hubs", "spfx")]
        + [as_state("hubs", "negative_only"), as_state("spfx", "provider_only")],
    )
    listed = _listed(capsys)
    assert listed["hubs"]["live_validation_state"] == "negative-only"
    assert listed["spfx"]["live_validation_state"] == "provider-only"
    assert listed["hubs"]["tenant_verified"] is False
    assert listed["spfx"]["tenant_verified"] is False

    assert main(["collector", "list"]) == 0
    out = capsys.readouterr().out
    assert "found nothing to report: reporting something is unproved" in out
    assert "its transport read a directory; this collector did not" in out
    assert not re.search(r"\s(negative|provider)-only$", out, re.MULTILINE)
    assert "1 only through their transport, 1 found nothing to report there" in out


def test_describe_says_what_the_proof_did_not_cover(capsys, forwarding_never_ran):
    assert main(["collector", "describe", "groups"]) == 0
    text = capsys.readouterr().out
    assert "GroupMember.Read.All" in text and "m365g entra group list" in text
    assert "What each run did not cover, newest first:" in text
    assert main(["collector", "describe", "forwarding"]) == 0
    assert "No directory has answered this read." in capsys.readouterr().out
    assert main(["collector", "describe", "nonsense"]) == 2
    assert "is not a collector" in capsys.readouterr().err


def test_each_run_s_limits_are_printed_under_that_run(capsys):
    """Every record's limits were printed as one list under one heading, so a
    limit an early run wrote, which a later run discharged, read as a limit
    of the proof that stands. Each is printed under its own run, newest first,
    for every collector with more than one run on record."""
    several = sorted(
        {r["collector"] for r in live_proof._registry()["records"]} - {None}
    )
    several = [name for name in several if len(live_proof.records(name)) > 1]
    assert several, "no collector has two runs on record to hold this to"
    for name in several:
        assert main(["collector", "describe", name]) == 0
        lines = capsys.readouterr().out.splitlines()
        runs = sorted(
            live_proof.records(name),
            key=lambda r: str(r.get("observed_at", "")),
            reverse=True,
        )
        headings = [
            next(
                i
                for i, line in enumerate(lines)
                if line.startswith(f"    {r['observed_at']}, ")
            )
            for r in runs
        ]
        assert headings == sorted(headings), name
        for at, record in enumerate(runs):
            end = headings[at + 1] if at + 1 < len(runs) else len(lines)
            under = lines[headings[at] + 1 : end]
            for limit in record.get("limitations", []):
                assert f"      - {limit}" in under, (name, record["observed_at"])


def test_describe_names_the_second_surface_as_the_capability_map_does(capsys):
    """Where the same facts can be read a second way, whether anybody compared
    the two, and what the comparison found: recorded for every collector and
    printed by none until now."""
    by_name = {c["name"]: c for c in capabilities.manifest()["capabilities"]}
    for name in collecting.SLICES:
        validation = by_name[name]["collector"]["validation"]
        assert main(["collector", "describe", name]) == 0
        out = capsys.readouterr().out
        surface = validation["second_surface"] or "none named"
        state = validation["second_surface_state"]
        assert f"  Second surface: {surface} ({state}).\n" in out, name
        if validation["divergence"]:
            assert f"  Where the two disagreed: {validation['divergence']}." in out


@pytest.mark.parametrize(
    ("stages", "reached"),
    [
        ({"acquisition": "attempted"}, "acquisition attempted"),
        ({"acquisition": "refused"}, "acquisition refused"),
        (
            {"acquisition": "proven", "evidence": "proven"},
            "proven through evidence",
        ),
        (
            {
                "acquisition": "proven",
                "evidence": "proven",
                "assessment": "not-applicable",
                "bundle": "proven",
                "consumer": "proven",
            },
            "proven through consumer",
        ),
        (
            {"acquisition": "proven", "evidence": "attempted", "bundle": "proven"},
            "proven through acquisition",
        ),
    ],
)
def test_a_run_is_said_to_reach_the_last_stage_it_proved_in_order(stages, reached):
    """A stage that does not exist for a capability is walked through; a stage
    that was not proven ends the run, whatever a later one claims."""
    assert _reached(stages) == reached


def test_the_text_listing_counts_the_two_states_apart_and_adds_nothing(capsys):
    assert main(["collector", "list"]) == 0
    text = capsys.readouterr().out
    assert "read a directory," in text and "did not." in text
    assert "for part of what they cover" in text
    assert "%" not in text and "score" not in text.lower()


def test_the_contract_test_names_its_fixtures_and_keeps_the_tenant_line_apart(
    capsys, forwarding_never_ran
):
    """A pass here is about the shape of the evidence. It must never read as a
    directory having answered."""
    assert main(["collector", "test", "hubs"]) == 0
    text = capsys.readouterr().out
    assert "Fixtures only. No tenant is reached" in text
    assert "[synthetic]" in text and "CONTRACT       2 of 2 fixtures hold" in text
    assert "TENANT         full" in text
    assert "this test did not establish it" in text
    # THE COUNTER-CHECK. A collector no directory has answered passes its
    # contract test all the same, and the two lines say different things.
    assert main(["collector", "test", "forwarding"]) == 0
    text = capsys.readouterr().out
    assert "fixtures hold" in text
    assert "TENANT         none: contract-tested only" in text


def test_every_collector_passes_its_contract_test(capsys):
    for name in collecting.SLICES:
        assert main(["collector", "test", name]) == 0, name
        capsys.readouterr()


def test_a_fixture_that_breaks_its_contract_fails_the_test(capsys, monkeypatch):
    from m365_governance import cli

    monkeypatch.setattr(
        cli,
        "validate_evidence_document",
        lambda document, location: [
            type("P", (), {"location": location, "message": "broken on purpose"})()
        ],
    )
    assert main(["collector", "test", "hubs"]) == 1
    text = capsys.readouterr().out
    assert "broken on purpose" in text and "0 of 2 fixtures hold" in text
