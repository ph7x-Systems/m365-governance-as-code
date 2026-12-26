"""The capability manifest: what this engine says it can do.

Nothing here reaches a tenant, and the manifest never does either — it is
computed from the slice registry, the rules, the fixtures and the schemas.

THE TWO THINGS THESE TESTS EXIST FOR:

1. **It is derived, so it cannot drift.** Every assertion below compares the
   manifest against the object that owns the fact, not against a copy. A test
   that pinned a count or a rule id would be the second authority the manifest
   exists to remove.
2. **It describes what is, never what is planned.** A capability nobody has run
   against a tenant says so; a permission nobody has established says so.
"""

from __future__ import annotations

import json

from m365_governance import capabilities, collecting, registry
from m365_governance.loader import load_rules
from m365_governance.resources import packaged

SCHEMAS = registry.SchemaRegistry.load(packaged("schemas"))
MANIFEST = capabilities.manifest()


def test_the_manifest_validates_against_the_contract_it_declares():
    contract = MANIFEST["$schema"]

    assert contract == registry.contract("capability-manifest")
    assert list(SCHEMAS.validator(contract).iter_errors(MANIFEST)) == []


def test_every_slice_appears_exactly_once():
    """Derived from the registry, so a new slice is described the day it exists
    rather than the day somebody remembers to add it here."""
    named = [c["name"] for c in MANIFEST["capabilities"]]

    assert sorted(named) == sorted(collecting.SLICES)
    assert len(named) == len(set(named))


def test_each_capability_carries_what_its_slice_declares():
    for capability in MANIFEST["capabilities"]:
        chosen = collecting.SLICES[capability["name"]]
        collector = capability["collector"]

        assert collector["kind"] == chosen.source
        assert collector["reads"] == list(chosen.reads)
        # The sentence, which is rendered from the state and any note.
        assert collector["live_validation"] == chosen.live_sentence()
        expected_state = chosen.live.name.lower().replace("_", "-")
        assert collector["live_validation_state"] == expected_state
        assert capability["describes"] == chosen.describes


def test_a_permission_nobody_established_says_so_rather_than_being_empty():
    """An invented permission is worse than an admitted gap: somebody grants it.

    The single list is derived from the access record, and names a permission
    only where every kind of sign-in the engine makes for the collection is
    documented with the same ones: a list merged from two kinds is held by
    neither."""
    from m365_governance import access

    for capability in MANIFEST["capabilities"]:
        name = capability["name"]
        permissions = capability["collector"]["permissions"]
        assert permissions == access.flat(name), name
        if permissions == ["not-established"]:
            continue
        made = [
            access.cell(name, kind)
            for kind in access.KINDS
            if access.cell(name, kind)["requirement"] != "not-supported"
        ]
        assert made, name
        for found in made:
            assert found["requirement"] == "documented", name
            assert sorted(access.names(found)) == sorted(permissions), name


def test_the_rules_a_capability_supports_are_the_ones_that_can_decide():
    """Derived by running them, and the difference is not cosmetic.

    Matching on workload and resource type alone answers "which rules could
    apply to a document of this shape", which for SharePoint is nearly all of
    them: `classification` came back owning fifteen rules it says nothing
    about. A rule belongs to a slice when it can reach an answer from what the
    slice collected.
    """
    from m365_governance.engine import evaluate
    from m365_governance.loader import load_json
    from m365_governance.results import Outcome

    rules = [r.data for r in load_rules(packaged("rules"))]

    for capability in MANIFEST["capabilities"]:
        chosen = collecting.SLICES[capability["name"]]
        if not chosen.produces_findings:
            continue
        # Every shape the slice declares, not one of them: a collector with
        # a branch feeds rules its primary fixture never reaches.
        decidable = set()
        for name in (chosen.shaped_like, *chosen.also_shaped_like):
            document = _fixture(name, load_json)
            decidable |= {
                result.rule_id
                for result in evaluate(rules, document).results
                if result.outcome is not Outcome.UNKNOWN
            }
        assert set(capability["consumed_by"]) == decidable, chosen.name
        assert decidable, f"{chosen.name} supports no rule and claims to"


def test_a_slice_no_rule_reads_names_what_does():
    """The price of the exception to the twin rule, kept in the manifest too."""
    for capability in MANIFEST["capabilities"]:
        chosen = collecting.SLICES[capability["name"]]
        if chosen.produces_findings:
            continue
        assert capability["consumed_by"] == []
        assert capability["consumer"] != "governance rules"
        assert capability["consumer"].strip()


def test_the_workload_a_capability_produces_is_read_from_its_own_evidence():
    from m365_governance.loader import load_json

    for capability in MANIFEST["capabilities"]:
        chosen = collecting.SLICES[capability["name"]]
        resource = _fixture(chosen.shaped_like, load_json)["resource"]

        assert capability["produces"]["workload"] == resource["workload"]
        assert capability["produces"]["resource_type"] == resource["type"]


def test_every_rule_carries_its_basis_and_its_limitations():
    """An outcome without a basis is an opinion with a severity attached."""
    on_disk = {r.data["id"]: r.data for r in load_rules(packaged("rules"))}

    assert {r["id"] for r in MANIFEST["rules"]} == set(on_disk)
    for rule in MANIFEST["rules"]:
        source = on_disk[rule["id"]]
        assert rule["basis"]["type"] == source["basis"]["type"]
        # A `convention` has no sources by design: the threshold is ours, and
        # the rationale is what carries it. Requiring a source there would
        # push somebody to attach a vendor page that does not say the thing.
        if rule["basis"]["type"] == "convention":
            assert rule["basis"]["rationale"], rule["id"]
        else:
            assert rule["basis"]["sources"], rule["id"]
        assert rule["service"] == source["service"]
        assert "passes_without_resolving" in rule["limitations"]


def test_every_contract_this_engine_holds_is_listed():
    assert MANIFEST["contracts"] == sorted(SCHEMAS.contracts())
    assert MANIFEST["$schema"] in MANIFEST["contracts"]


def test_the_versions_come_from_the_engine_and_the_bundle():
    from m365_governance import __version__

    assert MANIFEST["engine_version"] == __version__
    assert MANIFEST["contract_version"] == collecting._contract_version()


def test_nothing_planned_appears_and_nothing_shipped_is_hidden(forwarding_never_ran):
    """The manifest describes what is, and a gap says so out loud.

    The conditional-access slice was the live case for years: its provider had
    read a real tenant and the slice above it had not, so it was present with
    its own sentence rather than absent until the story was tidier.

    ON 2026-08-24 IT RAN, and the sentence moved because a record moved it --
    eleven documents from a real directory in the same run as the rest, with
    six rules reporting findings. What this test pins now is the other half of
    the same property: the state follows the register, so a capability cannot
    be shown as validated by anything except a record.
    """
    entry = next(
        c for c in MANIFEST["capabilities"] if c["name"] == "conditional-access"
    )

    assert entry["collector"]["kind"] == "graph"
    assert entry["collector"]["live_validation"] == "live-validated"
    assert entry["collector"]["permissions"] == ["Policy.Read.All"]

    # And a capability with no record still says so, in the same field.
    # `brand-center` was the control here until it ran on 2026-08-24; a control
    # that has since been proved is not a control, and `customization` stopped
    # being one the same way on 2026-11-11. `forwarding` is one: its collection
    # was attempted and failed, and a failure is not an acquisition.
    # Every collector has a record now, so the control is one with its
    # records withdrawn, in a manifest built after they were.
    never_run = next(
        c for c in capabilities.manifest()["capabilities"] if c["name"] == "forwarding"
    )
    assert "not live-validated" in never_run["collector"]["live_validation"]


def test_the_command_prints_the_same_document_it_publishes(capsys):
    from m365_governance.cli import main

    assert main(["capabilities", "--format", "json"]) == 0
    printed = json.loads(capsys.readouterr().out)

    assert printed == MANIFEST

    assert main(["capabilities"]) == 0
    text = capsys.readouterr().out
    for capability in MANIFEST["capabilities"]:
        assert capability["name"] in text


def test_the_questions_the_command_prints_are_the_contract_they_declare(capsys):
    """`--questions --format json` declared the capability manifest's contract.

    A document of its shape lacks five of the seven fields the manifest
    requires and carries one the manifest forbids, so a consumer that validated
    what it was told it had been given found six errors and no question. It
    declares a contract of its own shape now, and what the command prints is
    held to it.
    """
    from m365_governance.cli import main

    assert main(["capabilities", "--questions", "--format", "json"]) == 0
    printed = json.loads(capsys.readouterr().out)

    assert printed["$schema"] == registry.contract("capability-questions")
    assert printed["$schema"] != MANIFEST["$schema"]
    assert list(SCHEMAS.validator(printed["$schema"]).iter_errors(printed)) == []
    assert printed == json.loads(json.dumps(capabilities.questions(None)))
    assert [entry["id"] for entry in printed["questions"]] == [
        rule["id"] for rule in MANIFEST["rules"]
    ]


def test_the_command_reaches_no_tenant_and_reads_no_evidence():
    """It describes the engine. A network or a tenant would be a different
    command, and this one has no argument that could name either."""
    from m365_governance.cli import _build_parser

    actions = {
        action.dest
        for action in _build_parser()
        ._subparsers._group_actions[0]  # type: ignore[union-attr]
        .choices["capabilities"]
        ._actions
    }

    # `questions` is a second PROJECTION of the same document, not a second
    # source of it: it selects which view is printed and names no tenant.
    assert actions <= {"help", "rules", "format", "questions", "domains"}


def _fixture(name: str, load_json):
    for path in sorted(packaged("fixtures").glob(f"*/{name}.json")):
        return load_json(path)
    raise AssertionError(f"no fixture {name}")


def test_every_published_rule_is_fed_by_a_published_capability():
    """THE CATALOGUE'S OWN COVERAGE, and the metric this phase is measured by.

    A rule nobody can collect for answers `unknown` against every tenant, for
    ever, which is honest and is also product debt. The manifest is where that
    debt has to be visible, so this asserts the number rather than trusting a
    reading of it.

    It caught a real one. The manifest said `permissions` fed a single rule
    when it feeds three: a collector with a branch produces more than one
    shape, and the catalogue asked one of them which rules it decides. Two
    published rules looked uncollectable and were not.
    """
    from m365_governance import capabilities

    document = capabilities.manifest()
    fed = set()
    for capability in document["capabilities"]:
        fed |= set(capability.get("consumed_by") or [])
    published = {rule["id"] for rule in document["rules"]}
    assert not published - fed, (
        f"published rules no capability feeds: {sorted(published - fed)}. Each "
        "one answers unknown against every tenant, and the catalogue is where "
        "that has to be visible."
    )


def test_a_collector_with_a_branch_declares_every_shape_it_produces():
    """`permissions` collects a unique scope count only in the branch that
    walks items. Pairing it with a fixture from the other branch published a
    collector as feeding one rule while it fed three, and nothing went red."""
    from m365_governance import capabilities, collecting

    chosen = collecting.SLICES["permissions"]
    assert chosen.also_shaped_like, (
        "the permissions slice stopped declaring its second shape, and the "
        "catalogue will under-report it again"
    )
    rules = [r.data for r in load_rules(packaged("rules"))]
    primary = capabilities._decidable(rules, capabilities._named(chosen.shaped_like))
    every = set().union(
        *(capabilities._decidable(rules, d) for d in capabilities._shapes(chosen))
    )
    assert every > primary, (
        "the second shape adds nothing, so either the fixture is wrong or the "
        "declaration is decoration"
    )


def test_no_rule_decides_anything_from_evidence_that_is_not_there():
    """Empty facts, every shipped rule, and not one of them decides.

    The ladder is in `engine._evaluate` and the rule-by-rule tests cover it.
    What was never measured is the property across the SET: a rule whose
    condition happens to compare against a default would pass on a tenant
    nobody collected, and nothing would have said so. Missing evidence is
    `unknown`, and `unknown` is not a pass.
    """
    from m365_governance import engine
    from m365_governance.loader import load_rules
    from m365_governance.resources import packaged

    resource = {
        "workload": "sharepoint",
        "type": "site",
        "native_id": "https://example.invalid/sites/x",
    }
    decided = [
        rule["id"]
        for rule in (r.data for r in load_rules(packaged("rules")))
        if engine._evaluate(rule, {"facts": {}, "resource": resource}).outcome.value
        in ("pass", "fail")
    ]
    assert not decided, f"rules that decided without evidence: {decided}"


def test_every_answerable_question_has_the_evidence_it_requires():
    """A question is only answerable if its collector writes what it reads.

    `evidence_available` is derived from the fixtures that define each shape a
    slice writes, so this is measured against what ships rather than against a
    map somebody keeps. A rule that requires a path no feeding collector
    produces is a rule that can only ever be `unknown`, and that is a defect
    rather than a property.
    """
    from m365_governance import capabilities

    document = capabilities.questions(None)
    missing = [
        entry["id"]
        for entry in document["questions"]
        if not entry["evidence_available"]
    ]
    assert not missing, f"rules whose evidence no collector produces: {missing}"


def test_the_live_state_is_a_value_and_the_sentence_comes_from_it():
    """The states, and the prose beside them is rendered rather than typed.

    The field was a free string and the schema accepted any non-empty one, so
    five slices carried five phrasings and anything asking whether a question
    could be answered had to interpret prose. The sentence has to start with
    the state, or the two have drifted.

    THE SET IS READ FROM THE CONTRACT, not repeated here. It was written out as
    four names, a fifth arrived, and this test failed on the value rather than
    on anything being wrong with it: a list of allowed values kept in two
    places is the same defect the field itself was created to remove.
    """
    from m365_governance.collecting import Live
    from m365_governance.loader import load_json
    from m365_governance.resources import packaged

    schema = load_json(packaged("schemas") / "capability-manifest.schema.json")
    allowed = set(
        schema["$defs"]["collector"]["properties"]["live_validation_state"]["enum"]
    )
    assert {str(member.name).lower().replace("_", "-") for member in Live} == allowed, (
        "the engine's states and the contract's enum disagree"
    )

    for capability in MANIFEST["capabilities"]:
        collector = capability["collector"]
        state = collector["live_validation_state"]
        assert state in allowed
        expected = Live[state.upper().replace("-", "_")]
        assert collector["live_validation"].startswith(str(expected))


def test_how_far_validation_went_is_declared_and_not_left_to_prose():
    """`live_validation_state` says what was observed. It does not say what was
    checked about the observation, and those are different claims.

    A real acquisition proves the acquisition path and nothing else. A field can
    arrive from a real tenant and still be summed into a figure that means
    nothing, or change its JSON type with how much the collector found. Written
    as prose, that standard was one nobody could fail; declared per slice, a
    capability that has checked nothing has to publish that it has checked
    nothing.

    `not-yet-established` is a legitimate answer and is the default. What is
    refused is silence, and the incoherent pairs below.
    """
    from m365_governance.collecting import SECOND_SURFACE_STATES

    for capability in MANIFEST["capabilities"]:
        validation = capability["collector"]["validation"]
        state = validation["second_surface_state"]
        assert state in SECOND_SURFACE_STATES, (
            f"{capability['name']} publishes a comparison state nobody defined"
        )

        # A NAMED SURFACE AND A CLAIM THAT NONE EXISTS CANNOT BOTH BE TRUE.
        if state == "none-exists":
            assert not validation["second_surface"], (
                f"{capability['name']} says no second surface exists and names one"
            )
        if state in ("compared", "named-not-run"):
            assert validation["second_surface"], (
                f"{capability['name']} claims {state} without naming the surface"
            )
        # A divergence is what a comparison FOUND. It cannot precede one.
        if validation["divergence"]:
            assert state == "compared", (
                f"{capability['name']} records a divergence without a comparison"
            )
