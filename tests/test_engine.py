"""The engine: six states, bounded evaluation, and a fixed resolution order."""

from __future__ import annotations

import copy

import pytest

from conftest import DATA, evidence, sabotage
from m365_governance.engine import evaluate_rule, resolve
from m365_governance.results import Outcome

# ---------------------------------------------------------------------------
# SPO-SITE-001, a convention over a counted collection
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fixture,expected",
    [
        ("site-two-owners", Outcome.PASS),
        ("site-one-owner", Outcome.FAIL),
        ("site-owners-not-collected", Outcome.UNKNOWN),
        ("site-partial-expansion-decides", Outcome.PASS),
        ("site-partial-expansion-undecided", Outcome.UNKNOWN),
    ],
)
def test_site_rule_outcomes(site_rule, fixture, expected):
    assert evaluate_rule(site_rule, evidence(fixture)).outcome is expected


def test_permission_denied_is_not_a_pass(site_rule):
    result = evaluate_rule(site_rule, evidence("site-owners-not-collected"))
    assert result.outcome is Outcome.UNKNOWN
    assert not result.outcome.is_answer


def test_incomplete_expansion_still_decides_when_the_bound_settles_it(site_rule):
    """Three direct owners and one unexpanded group prove `at least 3`."""
    result = evaluate_rule(site_rule, evidence("site-partial-expansion-decides"))
    assert result.outcome is Outcome.PASS
    assert "at least 3" in result.message
    used = {e.path: e for e in result.evidence_used}
    assert used["owners.count"].lower_bound == 3
    assert used["owners.count"].exact is None


def test_a_lower_bound_can_prove_pass_and_never_fail(site_rule):
    """`minimum_count: 1` does not settle `owners < 2`: the group may hold one."""
    result = evaluate_rule(site_rule, evidence("site-partial-expansion-undecided"))
    assert result.outcome is Outcome.UNKNOWN


def test_invalid_evidence_for_the_site_rule(site_rule):
    broken = sabotage(
        evidence("site-two-owners"),
        lambda d: d["facts"].update(
            owners={"state": "invalid", "detail": "effective_count was 'several'"}
        ),
    )
    assert evaluate_rule(site_rule, broken).outcome is Outcome.INVALID_EVIDENCE


# ---------------------------------------------------------------------------
# SPO-LIST-001, a documented limit with an applicability
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fixture,expected",
    [
        ("list-within-limit", Outcome.PASS),
        ("list-over-limit", Outcome.FAIL),
        ("list-unique-permissions", Outcome.NOT_APPLICABLE),
        ("list-count-invalid", Outcome.INVALID_EVIDENCE),
        ("list-count-not-collected", Outcome.UNKNOWN),
        ("list-inheritance-not-collected", Outcome.UNKNOWN),
    ],
)
def test_list_rule_outcomes(list_rule, fixture, expected):
    assert evaluate_rule(list_rule, evidence(fixture)).outcome is expected


def test_not_applicable_is_not_a_pass(list_rule):
    result = evaluate_rule(list_rule, evidence("list-unique-permissions"))
    assert result.outcome is Outcome.NOT_APPLICABLE
    assert not result.outcome.is_answer


def test_unknown_applicability_does_not_become_not_applicable(list_rule):
    """Whether the rule speaks about this list is itself undecided."""
    result = evaluate_rule(list_rule, evidence("list-inheritance-not-collected"))
    assert result.outcome is Outcome.UNKNOWN


def test_the_fail_message_only_claims_what_the_rule_established(list_rule):
    """The v2.0 correction: applicability proves the inheritance clause."""
    result = evaluate_rule(list_rule, evidence("list-over-limit"))
    assert result.outcome is Outcome.FAIL
    assert "still inherits its permissions" in result.message
    used = {e.path: e for e in result.evidence_used}
    assert used["permissions.inheritance_broken"].exact is False


# ---------------------------------------------------------------------------
# Resolution order
# ---------------------------------------------------------------------------


def test_invalid_evidence_wins_over_not_applicable(list_rule):
    """A malformed value may not vanish beneath an applicability decision."""
    broken = sabotage(
        evidence("list-unique-permissions"),
        lambda d: d["facts"]["items"].update(
            count={"state": "invalid", "detail": "Expected integer"}
        ),
    )
    assert evaluate_rule(list_rule, broken).outcome is Outcome.INVALID_EVIDENCE


def test_not_applicable_wins_over_unknown(list_rule):
    """A rule that does not speak about this resource never says `unknown`."""
    broken = sabotage(
        evidence("list-unique-permissions"),
        lambda d: d["facts"]["items"].update(
            count={"state": "missing", "detail": "not returned"}
        ),
    )
    assert evaluate_rule(list_rule, broken).outcome is Outcome.NOT_APPLICABLE


# ---------------------------------------------------------------------------
# error: the engine describing itself, never the resource
# ---------------------------------------------------------------------------


def test_engine_failure_produces_error_and_not_a_finding(list_rule):
    broken = sabotage(list_rule, lambda r: r.pop("outcomes"))
    result = evaluate_rule(broken, evidence("list-over-limit"))
    assert result.outcome is Outcome.ERROR
    assert not result.outcome.is_answer
    assert result.engine_detail
    assert "not the resource" in result.message


# ---------------------------------------------------------------------------
# Path resolution
# ---------------------------------------------------------------------------


def test_a_path_absent_from_the_facts_is_missing_not_zero():
    resolved = resolve({}, "items.count")
    assert resolved.kind == "absent"
    assert resolved.value is None


def test_an_empty_list_is_observed_and_not_absence():
    """`[]` means observed, and there are none."""
    facts = {"sharing": {"links": {"state": "observed", "value": []}}}
    resolved = resolve(facts, "sharing.links")
    assert resolved.kind == "exact"
    assert resolved.value == []


# ---------------------------------------------------------------------------
# Unique permission scopes: a documented limit and a documented recommendation
# reading the same number
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fixture,hard_limit,recommended",
    [
        ("list-scopes-within-recommended", Outcome.PASS, Outcome.PASS),
        ("list-scopes-over-recommended", Outcome.PASS, Outcome.FAIL),
        ("list-scopes-over-hard-limit", Outcome.FAIL, Outcome.FAIL),
        ("list-scopes-not-counted", Outcome.UNKNOWN, Outcome.UNKNOWN),
        # The bound proves one and not the other, which is the whole point.
        ("list-scopes-counted-in-part", Outcome.UNKNOWN, Outcome.FAIL),
    ],
)
def test_scope_rules_on_the_same_number(fixture, hard_limit, recommended):
    from conftest import rule

    assert evaluate_rule(rule("SPO-LIST-002"), evidence(fixture)).outcome is hard_limit
    assert evaluate_rule(rule("SPO-LIST-003"), evidence(fixture)).outcome is recommended


def test_a_partial_count_is_a_lower_bound_not_an_absence():
    """Evidence is monotonic: a collector that stopped at 20,000 items saw at
    least what it counted. Treating that as absent throws away an answer."""
    from conftest import rule

    result = evaluate_rule(
        rule("SPO-LIST-003"), evidence("list-scopes-counted-in-part")
    )
    assert result.outcome is Outcome.FAIL
    used = {e.path: e for e in result.evidence_used}["permissions.unique_scope_count"]
    assert used.lower_bound == 6100
    assert used.exact is None


def test_a_partial_count_cannot_prove_the_higher_threshold():
    from conftest import rule

    result = evaluate_rule(
        rule("SPO-LIST-002"), evidence("list-scopes-counted-in-part")
    )
    assert result.outcome is Outcome.UNKNOWN


def test_not_counted_is_never_a_pass():
    """The collector did not look. A zero here would be an invention."""
    from conftest import rule

    for rule_id in ("SPO-LIST-002", "SPO-LIST-003"):
        result = evaluate_rule(rule(rule_id), evidence("list-scopes-not-counted"))
        assert result.outcome is Outcome.UNKNOWN
        assert not result.outcome.is_answer


def test_the_two_scope_rules_keep_different_bases():
    """Same number, different kind of claim. Collapsing them would put a
    performance recommendation under the same heading as a hard ceiling."""
    from conftest import rule

    assert rule("SPO-LIST-002")["basis"]["type"] == "documented-limit"
    assert rule("SPO-LIST-003")["basis"]["type"] == "documented-guidance"
    assert rule("SPO-LIST-002")["condition"]["value"] == 50000
    assert rule("SPO-LIST-003")["condition"]["value"] == 5000


# ---------------------------------------------------------------------------
# Sharing: a site that sets no default of its own
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fixture,expected",
    [
        ("site-sharing-anyone-default-anyone", Outcome.FAIL),
        ("site-sharing-anyone-default-direct", Outcome.PASS),
        # `None` means the site follows the tenant, and the tenant setting is
        # not in this document. Reading it as "not Anyone" would be a pass
        # built on nothing.
        ("site-sharing-inherits-tenant-default", Outcome.UNKNOWN),
        ("site-sharing-guests-only", Outcome.NOT_APPLICABLE),
        ("site-sharing-not-collected", Outcome.UNKNOWN),
    ],
)
def test_default_link_rule_on_real_enum_values(fixture, expected):
    from conftest import rule

    assert evaluate_rule(rule("SPO-SHARE-002"), evidence(fixture)).outcome is expected


def test_inheriting_the_tenant_default_is_never_a_pass():
    """Found by running the collector against a tenant: every site there
    reported `None`, which the rule would have read as a safe value."""
    from conftest import rule

    result = evaluate_rule(
        rule("SPO-SHARE-002"), evidence("site-sharing-inherits-tenant-default")
    )
    assert result.outcome is Outcome.UNKNOWN
    assert not result.outcome.is_answer


@pytest.mark.parametrize(
    ("fixture", "expected"),
    [
        ("site-sharing-default-permission-edit", Outcome.FAIL),
        ("site-sharing-default-permission-view", Outcome.PASS),
        # `None` is how the site says it sets no permission of its own. The
        # tenant's default is a tenant fact, so at site scope the honest
        # answer is that the rule has nothing to read here.
        ("site-sharing-default-permission-inherits", Outcome.NOT_APPLICABLE),
        ("site-sharing-anyone-default-direct", Outcome.PASS),
        # The required path in permission-denied state: never read as safe.
        ("site-sharing-not-collected", Outcome.UNKNOWN),
    ],
)
def test_default_link_permission_rule_on_real_enum_values(fixture, expected):
    from conftest import rule

    assert evaluate_rule(rule("SPO-SHARE-005"), evidence(fixture)).outcome is expected


@pytest.mark.parametrize(
    ("fixture", "expected"),
    [
        # The case SPO-CLASS-001's limitations describe in writing: the
        # string satisfies "is it classified" and enforces nothing.
        ("site-class-legacy-string", Outcome.FAIL),
        ("site-class-string-and-label", Outcome.PASS),
        # No string: there is nothing doing a label's job, whatever the
        # label situation is. That question belongs to 001.
        ("site-class-labelled", Outcome.NOT_APPLICABLE),
        ("site-class-group-unlabelled", Outcome.NOT_APPLICABLE),
    ],
)
def test_legacy_classification_rule_reads_the_written_gap(fixture, expected):
    from conftest import rule

    assert evaluate_rule(rule("SPO-CLASS-004"), evidence(fixture)).outcome is expected


# ---------------------------------------------------------------------------
# the organisation level: a different resource, not a bigger site
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fixture, expected",
    [
        ("tenant-sharing-default-anyone-and-edit", Outcome.FAIL),
        ("tenant-sharing-mitigated", Outcome.PASS),
        # Anyone links are not permitted at all, so the Anyone link cannot be
        # the default. Out of scope rather than a pass: nothing was mitigated.
        ("tenant-sharing-internal-only", Outcome.NOT_APPLICABLE),
    ],
)
def test_the_organisation_default_link_rule(fixture, expected):
    from conftest import rule

    assert evaluate_rule(rule("SPO-SHARE-003"), evidence(fixture)).outcome is expected


@pytest.mark.parametrize(
    "fixture, expected",
    [
        ("tenant-sharing-default-anyone-and-edit", Outcome.FAIL),
        ("tenant-sharing-mitigated", Outcome.PASS),
        ("tenant-sharing-internal-only", Outcome.NOT_APPLICABLE),
    ],
)
def test_what_an_anyone_link_permits(fixture, expected):
    from conftest import rule

    assert evaluate_rule(rule("SPO-SHARE-004"), evidence(fixture)).outcome is expected


def test_a_tenant_that_forbids_anyone_links_is_not_asked_for_evidence_it_has_none_of():
    """`tenant-sharing-internal-only` carries `file_anonymous_link_type` as
    `missing`, which is honest: the property has nothing to describe where the
    capability is Disabled. Applicability has to be decided before evidence is
    required, or every such tenant reports `unknown` on a question that does
    not apply to it."""
    from conftest import rule

    document = evidence("tenant-sharing-internal-only")
    assert document["facts"]["tenant_sharing"]["file_anonymous_link_type"]["state"] == (
        "missing"
    )

    result = evaluate_rule(rule("SPO-SHARE-004"), document)
    assert result.outcome is Outcome.NOT_APPLICABLE
    assert result.outcome is not Outcome.UNKNOWN


def test_the_two_tenant_rules_read_different_settings():
    """They come from one Microsoft page and one collector call, which makes
    them easy to collapse into one rule. Whether an Anyone link is the default
    and what an Anyone link permits have different remediations, and a tenant
    can be wrong about either one alone."""
    from conftest import rule

    mitigated = evidence("tenant-sharing-mitigated")
    facts = mitigated["facts"]["tenant_sharing"]

    # The default is safe and the permission is safe. Now break one at a time.
    half = copy.deepcopy(mitigated)
    half["facts"]["tenant_sharing"]["default_link_type"]["value"] = "AnonymousAccess"
    assert evaluate_rule(rule("SPO-SHARE-003"), half).outcome is Outcome.FAIL
    assert evaluate_rule(rule("SPO-SHARE-004"), half).outcome is Outcome.PASS

    other_half = copy.deepcopy(mitigated)
    other_half["facts"]["tenant_sharing"]["file_anonymous_link_type"]["value"] = "Edit"
    assert evaluate_rule(rule("SPO-SHARE-003"), other_half).outcome is Outcome.PASS
    assert evaluate_rule(rule("SPO-SHARE-004"), other_half).outcome is Outcome.FAIL

    assert facts["default_link_type"]["value"] == "Internal"  # fixture untouched


def test_the_declared_setting_is_kept_beside_the_effective_one():
    """Both are in the evidence. The rule reads the effective value; a reader
    needs the declared one to understand why it is missing."""
    facts = evidence("site-sharing-inherits-tenant-default")["facts"]["sharing"]
    assert facts["default_link_type"]["value"] == "None"
    assert facts["effective_default_link_type"]["state"] == "missing"
    assert "follows the tenant" in facts["effective_default_link_type"]["detail"]


@pytest.mark.parametrize(
    "value",
    [
        "Disabled",
        "ExternalUserSharingOnly",
        "ExternalUserAndGuestSharing",
        "ExistingExternalUserSharingOnly",
    ],
)
def test_the_capability_rule_uses_values_the_product_returns(value):
    """Read out of the loaded PnP assemblies and confirmed against a tenant.
    A rule comparing against "Anyone" would have matched nothing."""
    from conftest import rule

    assert rule("SPO-SHARE-001")["condition"]["value"] in {
        "Disabled",
        "ExternalUserSharingOnly",
        "ExternalUserAndGuestSharing",
        "ExistingExternalUserSharingOnly",
    }
    assert value  # the four the enum defines


# ---------------------------------------------------------------------------
# Modernity: three facts, three rules, and one trap the tenant showed
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fixture,publishing,master,css",
    [
        ("site-modern-clean", Outcome.PASS, Outcome.PASS, Outcome.PASS),
        ("site-modern-publishing-on", Outcome.FAIL, Outcome.PASS, Outcome.PASS),
        ("site-modern-custom-master", Outcome.PASS, Outcome.FAIL, Outcome.FAIL),
        ("site-modern-not-read", Outcome.UNKNOWN, Outcome.UNKNOWN, Outcome.UNKNOWN),
    ],
)
def test_modernity_rules(fixture, publishing, master, css):
    from conftest import rule

    assert (
        evaluate_rule(rule("SPO-MODERN-001"), evidence(fixture)).outcome is publishing
    )
    assert evaluate_rule(rule("SPO-MODERN-003"), evidence(fixture)).outcome is master
    assert evaluate_rule(rule("SPO-MODERN-004"), evidence(fixture)).outcome is css


def test_a_subsite_on_the_default_master_page_passes():
    """The trap the tenant showed. On the root site the default master page
    reads `/_catalogs/masterpage/seattle.master`; on a subsite the same
    default reads `/sites/x/_catalogs/masterpage/seattle.master`. A rule
    comparing paths would have reported every site that is not the root."""
    from conftest import rule

    document = evidence("site-modern-subsite-default-master")
    assert (
        document["facts"]["web"]["custom_master_url"]["value"]
        == "/sites/finance/_catalogs/masterpage/seattle.master"
    )
    assert (
        document["facts"]["web"]["custom_master_page_file"]["value"] == "seattle.master"
    )
    assert evaluate_rule(rule("SPO-MODERN-003"), document).outcome is Outcome.PASS


def test_the_publishing_rule_quotes_the_identifier_from_a_source():
    """The GUID is a documented claim, so it sits next to the document it came
    from rather than in a collector nobody reviews for that."""
    from conftest import rule

    data = rule("SPO-MODERN-001")
    assert data["condition"]["value"] == "94C94CA6-B32F-4DA9-A9E3-1F3D343D7ECB"
    urls = [s["url"] for s in data["basis"]["sources"]]
    assert any("spmt-supported-site-features" in u for u in urls)


def test_no_rule_calls_a_page_classic():
    """The collector reports pages in the library that the modern API did not
    return. A page can be absent from that list for reasons other than being
    classic, and naming the count would be the inference this refuses."""
    from m365_governance.loader import load_rules

    for loaded in load_rules(DATA / "rules"):
        text = loaded.path.read_text().lower()
        for path in ("classic_pages", "classic_page_count"):
            assert path not in text, f"{loaded.path.name} reads {path}"


# ---------------------------------------------------------------------------
# SPFx: one rule, and three that the evidence cannot support
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fixture,expected",
    [
        ("site-spfx-current", Outcome.PASS),
        ("site-spfx-behind", Outcome.FAIL),
        ("site-spfx-no-catalog", Outcome.UNKNOWN),
        ("site-spfx-pages-unreconciled", Outcome.UNKNOWN),
    ],
)
def test_spfx_version_rule(fixture, expected):
    from conftest import rule

    assert evaluate_rule(rule("SPO-SPFX-001"), evidence(fixture)).outcome is expected


def test_a_package_id_is_not_a_component_id():
    """The reason there is no rule about an unused solution.

    On a real tenant the same web part appears as `24cc778a-…` on a page and
    `9a131334-…` in the catalog. AppMetadata does not list the components a
    package contains, so the two cannot be joined without matching on titles.
    """
    catalog = evidence("site-spfx-behind")["facts"]["spfx"]["solutions"]["value"]
    package_ids = {s["id"] for s in catalog}
    assert package_ids == {"50106710-0000-4000-8000-000000000001"}

    from m365_governance.loader import load_rules

    for loaded in load_rules(DATA / "rules"):
        text = loaded.path.read_text().lower()
        for forbidden in ("unused", "orphan", "not in use", "web_part_id"):
            assert forbidden not in text or "no rule" in text, (
                f"{loaded.path.name} mentions {forbidden!r}"
            )


def test_a_collector_that_cannot_count_says_so():
    """A run reported 9 pages, 8 inspected and 7 unreadable. Fifteen outcomes
    for nine pages, every number believable on its own."""
    facts = evidence("site-spfx-pages-unreconciled")["facts"]
    assert facts["pages"]["inspected"]["state"] == "invalid"
    assert facts["spfx"]["reconciled"]["state"] == "invalid"
    assert "cannot all be true" in facts["pages"]["inspected"]["detail"]


def test_an_unreconciled_count_is_invalid_evidence_not_a_pass():
    """The fix is in the collector, not in another collection, which is what
    separates invalid-evidence from unknown."""
    from m365_governance.engine import resolve

    resolved = resolve(
        evidence("site-spfx-pages-unreconciled")["facts"], "pages.inspected"
    )
    assert resolved.kind == "invalid"


# ---------------------------------------------------------------------------
# Activity: the date that moves for a person, not for a process
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fixture,expected",
    [
        ("site-activity-recent", Outcome.PASS),
        ("site-activity-stale", Outcome.FAIL),
        ("site-activity-locked", Outcome.NOT_APPLICABLE),
        ("site-activity-archived", Outcome.NOT_APPLICABLE),
        ("site-activity-not-read", Outcome.UNKNOWN),
    ],
)
def test_activity_rule(fixture, expected):
    from conftest import rule

    assert (
        evaluate_rule(rule("SPO-ACTIVITY-001"), evidence(fixture)).outcome is expected
    )


def test_the_rule_reads_the_user_date_and_not_the_item_date():
    """The whole rule. On a real tenant every site reported
    LastItemModifiedDate as the day of collection, because a system process
    had touched all of them. Two of the three had gone over a year without a
    person."""
    from conftest import rule

    data = rule("SPO-ACTIVITY-001")
    assert data["condition"]["evidence"] == "activity.days_since_user_change"

    stale = evidence("site-activity-stale")["facts"]["activity"]
    assert stale["last_item_modified"]["raw"]["field"] == "LastItemModifiedDate"
    assert stale["last_user_modified"]["raw"]["field"] == "LastItemUserModifiedDate"
    # Touched today by something, untouched for 440 days by anybody.
    assert stale["last_item_modified"]["value"].startswith("2026-08-06")
    assert stale["days_since_user_change"]["value"] == 440


def test_a_site_nobody_may_change_is_not_a_site_nobody_wants():
    """Locked and archived are decisions. Reporting them beside the accidents
    buries the decision."""
    from conftest import rule

    for fixture in ("site-activity-locked", "site-activity-archived"):
        result = evaluate_rule(rule("SPO-ACTIVITY-001"), evidence(fixture))
        assert result.outcome is Outcome.NOT_APPLICABLE
        assert not result.outcome.is_answer
        assert "somebody decided about" in result.message


def test_the_day_count_is_tied_to_when_the_evidence_was_collected():
    """A gap in days is only true relative to a moment, and the moment is in
    the provenance beside it."""
    document = evidence("site-activity-stale")
    assert document["provenance"]["collected_at"].startswith("2026-08-06")
    assert (
        document["facts"]["activity"]["days_since_user_change"]["raw"]["field"]
        == "LastItemUserModifiedDate vs collected_at"
    )


# ---------------------------------------------------------------------------
# Classification
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fixture,expected",
    [
        ("site-class-unlabelled", Outcome.FAIL),
        ("site-class-group-unlabelled", Outcome.FAIL),
        ("site-class-labelled", Outcome.PASS),
        ("site-class-label-unresolved", Outcome.PASS),
        ("site-class-legacy-string", Outcome.PASS),
        ("site-class-not-read", Outcome.UNKNOWN),
        ("site-class-invalid", Outcome.INVALID_EVIDENCE),
    ],
)
def test_class_001_unclassified_site(fixture, expected):
    from conftest import rule

    assert evaluate_rule(rule("SPO-CLASS-001"), evidence(fixture)).outcome is expected


@pytest.mark.parametrize(
    "fixture,expected",
    [
        ("site-class-label-unresolved", Outcome.FAIL),
        ("site-class-labelled", Outcome.PASS),
        ("site-class-unlabelled", Outcome.NOT_APPLICABLE),
        ("site-class-legacy-string", Outcome.NOT_APPLICABLE),
        ("site-class-not-read", Outcome.UNKNOWN),
        ("site-class-label-invalid", Outcome.INVALID_EVIDENCE),
    ],
)
def test_class_002_label_without_a_name(fixture, expected):
    from conftest import rule

    assert evaluate_rule(rule("SPO-CLASS-002"), evidence(fixture)).outcome is expected


@pytest.mark.parametrize(
    "fixture,expected",
    [
        ("site-class-group-unlabelled", Outcome.FAIL),
        ("site-class-labelled", Outcome.PASS),
        ("site-class-unlabelled", Outcome.NOT_APPLICABLE),
        ("site-class-label-unresolved", Outcome.NOT_APPLICABLE),
        ("site-class-not-read", Outcome.UNKNOWN),
        ("site-class-label-invalid", Outcome.INVALID_EVIDENCE),
    ],
)
def test_class_003_group_site_without_a_label(fixture, expected):
    from conftest import rule

    assert evaluate_rule(rule("SPO-CLASS-003"), evidence(fixture)).outcome is expected


def test_an_empty_label_is_an_observation_and_not_a_gap():
    """The correction the tenant forced.

    The first version of the collector reported an empty SensitivityLabelId as
    `missing`, and then derived `classified: false` from it: an answer built
    out of an admission of ignorance. A property that loaded and came back
    empty is SharePoint saying there is no label, and only a property that
    could not be read is a gap.
    """
    unlabelled = evidence("site-class-unlabelled")["facts"]["classification"]
    assert unlabelled["label_applied"]["state"] == "observed"
    assert unlabelled["label_applied"]["value"] is False
    assert unlabelled["classified"]["state"] == "observed"

    denied = evidence("site-class-not-read")["facts"]["classification"]
    assert denied["label_applied"]["state"] == "permission-denied"
    assert denied["classified"]["state"] == "permission-denied"


def test_a_site_nobody_could_read_is_never_reported_as_unclassified():
    """Six of 53 sites refused this identity outright. Reporting them beside
    the sites that genuinely carry no label would have been the whole project
    failing at its own premise."""
    from conftest import rule

    for rule_id in ("SPO-CLASS-001", "SPO-CLASS-002", "SPO-CLASS-003"):
        result = evaluate_rule(rule(rule_id), evidence("site-class-not-read"))
        assert result.outcome is Outcome.UNKNOWN
        assert not result.outcome.is_answer
        assert "not a pass" in result.message


def test_classification_is_never_inferred_from_the_site_name():
    """No rule reads a title, a url or a template. The evidence a
    classification rule may consume is the label and the classification
    string, and nothing else carries a name."""
    from conftest import rule

    named = {"display_name", "url", "title", "name", "template"}
    for rule_id in ("SPO-CLASS-001", "SPO-CLASS-002", "SPO-CLASS-003"):
        for requirement in rule(rule_id)["evidence_requirements"]:
            path = requirement["path"]
            assert path.startswith("classification.")
            assert not named & set(path.split("."))


def test_the_label_id_and_the_label_name_are_separate_facts():
    """A site can carry a label whose definition this identity cannot resolve.
    Collapsing the two would report it as unlabelled, which is the one answer
    that is certainly wrong."""
    unresolved = evidence("site-class-label-unresolved")["facts"]["classification"]
    assert unresolved["label_applied"]["value"] is True
    assert unresolved["label_id"]["state"] == "observed"
    assert unresolved["label_name"]["state"] == "missing"
    assert unresolved["label_resolved"]["value"] is False
    # Still classified: SPO-CLASS-001 must pass on it.
    assert unresolved["classified"]["value"] is True


# ---------------------------------------------------------------------------
# The two site conventions that shipped without a behaviour test
#
# Both were validated by `test_authored_rules_pass_every_layer`, which proves a
# rule is well formed and proves nothing about what it decides. The docstring
# on that test says a rule added without a test would pass silently, and these
# two are what passing silently looks like: fixtures on disk, every outcome
# reachable, and nothing asserting which fixture produces which.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fixture,expected",
    [
        # A named administrator exists among the groups: the rule is satisfied
        # by one person, and the groups beside them are not a defect.
        ("site-named-and-group-admins", Outcome.PASS),
        # Every administrator is a group. Somebody in there can act, once the
        # right person is found, and finding them is the part that happens
        # during an incident.
        ("site-groups-only-admins", Outcome.FAIL),
        # Not read is not empty. A site whose administrators were never
        # collected cannot be said to lack a person.
        ("site-owners-not-collected", Outcome.UNKNOWN),
    ],
)
def test_a_site_needs_an_administrator_who_is_a_person(fixture, expected):
    from conftest import rule

    assert evaluate_rule(rule("SPO-SITE-002"), evidence(fixture)).outcome is expected


def test_the_administrator_rule_names_the_count_it_found():
    """A pass that cannot say how many people it found is an opinion. The
    message carries the number, because the reader's next question is whether
    one named administrator is enough for this site."""
    from conftest import rule

    result = evaluate_rule(
        rule("SPO-SITE-002"), evidence("site-named-and-group-admins")
    )
    assert result.outcome is Outcome.PASS
    assert "2" in result.message


@pytest.mark.parametrize(
    "fixture,expected",
    [
        ("site-storage-comfortable", Outcome.PASS),
        ("site-storage-nearly-full", Outcome.FAIL),
        # No quota, no percentage of it. The rule declines rather than
        # inventing a denominator, which is what a zero would have been.
        ("site-storage-no-quota", Outcome.NOT_APPLICABLE),
        # The figures were never read, so how full it is stays open.
        ("site-two-owners", Outcome.UNKNOWN),
    ],
)
def test_a_site_near_its_quota_is_close_to_stopping(fixture, expected):
    from conftest import rule

    assert evaluate_rule(rule("SPO-SITE-003"), evidence(fixture)).outcome is expected


def test_the_storage_rule_shows_the_arithmetic_it_judged_on():
    """The threshold is ours, not Microsoft's, so the message has to hand the
    reader both numbers and the percentage between them: a convention that
    shows only its verdict cannot be argued with, and this one is meant to be
    ignorable by a tenant that grants storage on request."""
    from conftest import rule

    result = evaluate_rule(rule("SPO-SITE-003"), evidence("site-storage-nearly-full"))
    assert result.outcome is Outcome.FAIL
    for numero in ("24100", "25600", "94"):
        assert numero in result.message, f"the message drops {numero}"


def test_no_produced_document_carries_a_score_a_percentage_or_a_grade():
    """`D5` as a gate rather than as a paragraph.

    An aggregate proposed as a trust score, over complete, partial and unknown
    observations at once, is the artefact this product exists to replace. It
    was refused in prose and reviewed by reading, which held until a figure
    summed quantities that are not commensurable and read as a licence count.

    This does not attempt to recognise a bad aggregate by arithmetic. It refuses
    the SHAPES an aggregate arrives in: a field whose name promises a single
    number over unlike things, and a rendered percentage in a document about
    outcomes. Coverage is reported as the facts it is made of, so a document
    that needs one of these names has stopped doing that.
    """
    import json
    import re

    from conftest import DATA

    #: Names that promise one number over unlike observations. `partial` and
    #: `percentage_of` are absent on purpose: a count of things in a state is a
    #: fact, and this is about the single figure that replaces them.
    FORBIDDEN = re.compile(
        r"\b("
        r"score|scoring|grade|rating|ranked_?score|"
        r"compliance_(score|percent\w*)|health_(score|percent\w*)|"
        r"maturity|posture_score|overall_(score|result|health)"
        r")\b",
        re.IGNORECASE,
    )
    PERCENT = re.compile(r"\b\d{1,3}(\.\d+)?\s?%")

    offenders = []
    for path in sorted(DATA.glob("**/*.json")):
        text = path.read_text(encoding="utf-8")
        document = json.loads(text)

        def walk(node, where="", name=path.name):
            if isinstance(node, dict):
                for key, value in node.items():
                    if FORBIDDEN.search(key):
                        offenders.append(f"{name}: field {where}.{key}")
                    walk(value, f"{where}.{key}", name)
            elif isinstance(node, list):
                for item in node:
                    walk(item, where, name)
            elif isinstance(node, str) and PERCENT.search(node):
                # PROSE IS NOT A PRODUCED VALUE. A percentage inside a quoted
                # vendor limit is evidence; one inside a schema description is
                # documentation, and the first thing this caught was the
                # sentence explaining why percentages are refused.
                prose = any(
                    part in where
                    for part in (".description", ".$comment", "._comment", ".detail")
                )
                if not prose and "raw" not in where and "source" not in where:
                    offenders.append(f"{name}: percentage in {where}")

        walk(document)

    assert not offenders, (
        "a produced document carries an aggregate this product refuses:\n  "
        + "\n  ".join(offenders)
    )


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("site-customization-script-permitted", Outcome.FAIL),
        ("site-customization-surfaces-observed", Outcome.PASS),
        ("site-customization-pages-feature-absent", Outcome.PASS),
        ("site-customization-tenant-read-not-made", Outcome.UNKNOWN),
    ],
)
def test_custom_script_is_read_in_the_direction_the_flag_runs(fixture, outcome):
    """`SPO-SCRIPT-001`, and the inversion it was one name away from.

    The evidence fact held `DenyAddAndCustomizePages` under the name
    `custom_script`, so true meant custom script is BLOCKED. A rule written
    against that name reports every protected site as permissive. The fact is
    now `custom_script_denied` and this asserts all four outcomes, including
    the one no fixture reached until the rule was written.

    `tenant-read-not-made` is `unknown` and never a pass: the setting comes
    from a tenant-scoped read, and a run that did not make one has established
    nothing about it.
    """
    from conftest import rule

    assert evaluate_rule(rule("SPO-SCRIPT-001"), evidence(fixture)).outcome is outcome


def test_the_platform_declining_to_answer_is_not_a_finding():
    """`DenyAddAndCustomizePagesStatus` has three values and the third is
    `Unknown`.

    Found by provoking the state in a tenant, which is the only way it could
    have been found: the property is an enum, `[bool]` on any of its values is
    true, and a site that PERMITTED custom script was collected as denying it.
    Every hand-written fixture used real booleans and agreed with the code.

    `Unknown` is the platform not committing, and this refuses to commit for it.
    """
    from conftest import rule

    result = evaluate_rule(
        rule("SPO-SCRIPT-001"), evidence("site-customization-script-status-unknown")
    )

    assert result.outcome is Outcome.UNKNOWN


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-conditional-access-report-only", Outcome.FAIL),
        ("entra-conditional-access-mfa-for-admins", Outcome.PASS),
    ],
)
def test_a_policy_in_report_only_mode_is_read_as_enforcing_nothing(fixture, outcome):
    """`CA-STATE-001`, the first rule this engine carries outside SharePoint.

    THE FAMILY HAD NO RULES FOR TWO REASONS AT ONCE, and only one of them was
    a decision. The recorded one still stands: Microsoft publishes no normative
    conclusion about which Conditional Access policies an organisation should
    have, so this engine will not invent a threshold and call a tenant short of
    it. The unrecorded one was a defect. The collector published each policy as
    a single fact holding the entire Graph object, so an evidence path could
    address the fact and never a field inside it: `..._policies.state` resolved
    to the word `observed`, which is the FACT's state, and the policy's own
    state was unreachable. A rule written before that was fixed would have
    evaluated `unknown` against every tenant that ever ran it.

    What the rule asserts is not what the tenant ought to have. It is whether
    what the tenant HAS is doing anything, in Microsoft's own words: a policy
    in report-only mode is evaluated at every sign-in and enforces neither
    grant controls nor session controls. An organisation reading its own portal
    sees the policy listed, and listed is not enforcing.

    Both branches are asserted here because a rule proved on one branch is a
    rule nobody proved decides anything.
    """
    from conftest import rule

    assert evaluate_rule(rule("CA-STATE-001"), evidence(fixture)).outcome is outcome


def test_a_policy_that_is_not_report_only_is_not_thereby_enforcing():
    """The pass this rule issues is narrow, and the rule says so itself.

    `enabled` means the policy is not in report-only mode. It does not mean the
    policy grants or blocks anything: a policy scoped to no user, or carrying
    no control, is `enabled` and enforces exactly as much as a report-only one.
    That is written into the rule as `passes_without_resolving` rather than
    left for a reader to discover, because a pass whose limits are unpublished
    is the second authority this product exists to remove.
    """
    from conftest import rule

    passing = rule("CA-STATE-001")

    assert (passing.get("limitations") or {}).get("passes_without_resolving"), (
        "CA-STATE-001 must publish what its pass does not establish; a policy "
        "that is merely not report-only may still enforce nothing"
    )


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-conditional-access-everyone-no-exclusion", Outcome.FAIL),
        ("entra-conditional-access-everyone-with-break-glass", Outcome.PASS),
        ("entra-conditional-access-scoped-to-a-group", Outcome.NOT_APPLICABLE),
    ],
)
def test_a_policy_for_everyone_with_nothing_excluded_has_no_way_back(fixture, outcome):
    """`CA-RECOVERY-001`, and the operator that would have made it pass silently.

    The condition was first written as `not-exists excluded_users`, which is
    the obvious reading and is wrong: a policy that excludes nobody publishes
    three arrays that are PRESENT AND EMPTY, so the rule passed on exactly the
    case it exists to catch. The path grammar has no way to say *this array is
    empty*, so the collector counts the three exclusion lists together and the
    rule reads the number.

    Counting all three matters. A policy excluding one group and no users has a
    recovery path, and a rule reading `excludeUsers` alone would have called it
    a lockout.

    The scope lives in applicability rather than in the condition: a policy
    scoped to one group and excluding nobody has the same shape and is not the
    lockout, because the administrators outside it can still sign in.
    """
    from conftest import rule

    assert evaluate_rule(rule("CA-RECOVERY-001"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-conditional-access-everyone-no-exclusion", Outcome.FAIL),
        ("entra-conditional-access-everyone-with-break-glass", Outcome.FAIL),
        ("entra-conditional-access-scoped-to-a-group", Outcome.PASS),
    ],
)
def test_a_user_scope_does_not_reach_workload_identities(fixture, outcome):
    """`CA-SCOPE-001`, and it fires where the belief forms rather than where
    the gap is.

    Microsoft: "Calls made by service principals aren't blocked by Conditional
    Access policies scoped to users." Every user-scoped policy has that gap.
    The one an organisation reads as covering everything is the one including
    `All`, which is why the break-glass fixture still fails: adding an
    exclusion gives a recovery path and changes nothing about what the policy
    reaches.
    """
    from conftest import rule

    assert evaluate_rule(rule("CA-SCOPE-001"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("exchange-forwarding-ambiguous-mode", Outcome.FAIL),
        ("exchange-forwarding-explicitly-off", Outcome.PASS),
        ("exchange-forwarding-remote-domains-allow", Outcome.PASS),
    ],
)
def test_a_forwarding_mode_whose_meaning_is_not_in_the_value(fixture, outcome):
    """`EXO-FORWARD-001`, and it is this product's thesis written by the vendor.

    `AutoForwardingMode: Automatic` was equivalent to On when introduced. In
    2021 it became Off for new organisations and for existing ones that were
    not actively using it, and stayed On for those that were. Two tenants
    showing the same word have opposite behaviour, decided by history rather
    than by anything readable today.

    Microsoft does not ask anybody to reason about it. It says to stop using
    it: "Because the behavior can differ by organization, configure On -
    Forwarding is enabled or Off - Forwarding is disabled instead."

    A report rendering `Automatic` as a value has rendered a word that does not
    carry its own meaning.
    """
    from conftest import rule

    assert evaluate_rule(rule("EXO-FORWARD-001"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("exchange-forwarding-remote-domains-allow", Outcome.FAIL),
        ("exchange-forwarding-ambiguous-mode", Outcome.PASS),
        ("exchange-forwarding-explicitly-off", Outcome.PASS),
    ],
)
def test_a_remote_domain_block_does_not_reach_what_an_admin_configured(
    fixture, outcome
):
    """`EXO-FORWARD-002`, and the pass is the half that matters.

    A remote domain's `AutoForwardEnabled` overrides forwarding a USER set
    through an Inbox rule or Outlook on the web. Microsoft states what it does
    not reach: "When admins use other methods to configure automatic forwarding
    for users, the forwarded messages aren't affected by the remote domain
    settings."

    So a tenant blocking every remote domain and reporting that automatic
    forwarding is disabled has described one of the two ways mail leaves. It is
    the `custom script disabled` shape in another workload: a real control,
    correctly reported, and a conclusion wider than the control.
    """
    from conftest import rule

    assert evaluate_rule(rule("EXO-FORWARD-002"), evidence(fixture)).outcome is outcome


# ---------------------------------------------------------------------------
# the directory's own settings: seven rules, and not one of them about a site
# ---------------------------------------------------------------------------
#
# WHY THIS BLOCK EXISTS, WRITTEN WHERE IT IS PROVED. This catalogue reached
# twenty-six rules of which twenty-one were SharePoint, and the cause was never
# that Microsoft documents less about the rest of Microsoft 365. It was that
# the rest was not collected. These read two Graph surfaces that decide what
# every user in a tenant may do and how many accounts may do anything at all.


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-global-administrators-too-many", Outcome.FAIL),
        ("entra-global-administrators-healthy", Outcome.PASS),
        ("entra-global-administrators-single-account", Outcome.PASS),
    ],
)
def test_five_or_more_global_administrators_is_microsofts_own_number(fixture, outcome):
    """`ENTRA-ROLE-001`, and the reason it is a `documented-limit` and not a
    convention.

    Almost nothing in identity governance has a published threshold. This does:
    "Microsoft recommends that you assign the Global Administrator role to
    fewer than five people", and the Microsoft Entra overview draws an alert
    card at the same five. A number this engine chose would make a pass mean
    nothing; this number is the one the vendor's own product acts on.

    The single-account fixture passes here on purpose. Being below the ceiling
    is what this rule reads, and being below the floor is a different finding
    with a different identifier -- one rule, one claim.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-ROLE-001"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-global-administrators-single-account", Outcome.FAIL),
        ("entra-global-administrators-healthy", Outcome.PASS),
        ("entra-global-administrators-too-many", Outcome.PASS),
    ],
)
def test_a_tenant_with_one_global_administrator_has_no_way_back(fixture, outcome):
    """`ENTRA-ROLE-002`, the floor beneath `ENTRA-ROLE-001`'s ceiling.

    The two rules read the same number and disagree about which direction is
    the finding, which is exactly why they are two rules. A tenant of seven
    administrators is over-exposed and can still recover; a tenant of one is
    lean and cannot. Microsoft asks for two accounts permanently holding the
    role "where normal accounts can't be used or all other administrators are
    accidentally locked out", and two is the smallest number at which that
    recommendation can be met at all.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-ROLE-002"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-global-administrators-all-synced", Outcome.FAIL),
        ("entra-global-administrators-healthy", Outcome.PASS),
        ("entra-global-administrators-principal-refused", Outcome.UNKNOWN),
    ],
)
def test_every_administrator_synced_from_on_premises_shares_one_dependency(
    fixture, outcome
):
    """`ENTRA-ROLE-003`, and the applicability that keeps nothing from becoming a
    finding.

    Microsoft's recommendation names the origin as well as the role: "two
    cloud-only emergency access accounts permanently assigned the Global
    Administrator role". An account synchronised from on-premises inherits the
    availability of the directory it came from, and that directory being
    unreachable is one of the scenarios the account exists for.

    Zero cloud-only out of zero users is not the same sentence as zero out of
    three, so the rule only asks where a user assignment was actually observed.
    And one synchronised account read beside one that was refused is not
    every account: the count is a lower bound, and the rule does not fail.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-ROLE-003"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-authorization-policy-open-defaults", Outcome.FAIL),
        ("entra-authorization-policy-restrained", Outcome.PASS),
        ("entra-authorization-policy-future-invitations", Outcome.UNKNOWN),
    ],
)
def test_everyone_includes_the_guests_who_were_already_invited(fixture, outcome):
    """`ENTRA-AUTH-001`. Microsoft defines the value, and the definition is the
    finding: `everyone` means "Allow everyone in the organization, including
    guests, to invite guests". It is also the default outside US Government, so
    this is a setting nobody chose rather than one somebody chose badly.

    `future-invitations` is a member this read did not ask for: Graph names it
    `unknownFutureValue`, which is not `everyone` and is not anything else.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-AUTH-001"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-authorization-policy-open-defaults", Outcome.FAIL),
        ("entra-authorization-policy-restrained", Outcome.PASS),
    ],
)
def test_consent_to_risky_apps_is_microsofts_recommendation_not_ours(fixture, outcome):
    """`ENTRA-AUTH-002`, whose position is written into the API reference itself.

    "We recommend keeping allowUserConsentForRiskyApps as `false`. Default
    value is `false`." Both halves matter: the position is Microsoft's, so a
    finding is not this engine's opinion about consent; and `false` is the
    default, so `true` is a value somebody set deliberately and the remediation
    starts with finding out why.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-AUTH-002"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-authorization-policy-directory-unreadable", Outcome.FAIL),
        ("entra-authorization-policy-open-defaults", Outcome.PASS),
        ("entra-authorization-policy-restrained", Outcome.PASS),
    ],
)
def test_a_finding_that_fires_because_somebody_tightened_something(fixture, outcome):
    """`ENTRA-AUTH-003`, and it is the only rule here whose finding points the other
    way.

    Microsoft's reference for `allowedToReadOtherUsers` says "**DO NOT SET THIS
    VALUE TO `false`**" -- capitals theirs. The setting looks like data
    minimisation and is not: it breaks every feature across Microsoft 365 that
    resolves a person, and hides the directory from nobody who holds a token.

    THE RULE IS HERE FOR A REASON BEYOND ITS OWN FINDING. A catalogue whose
    every rule says "turn something off" teaches an organisation that
    tightening is always safe, and the first time that is wrong it is wrong in
    a way nobody is looking for. The restrained fixture passes both this and
    the rules about open defaults, which is the point: tightened and correct
    are not the same axis.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-AUTH-003"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-authorization-policy-open-defaults", Outcome.FAIL),
        ("entra-authorization-policy-restrained", Outcome.PASS),
    ],
)
def test_a_user_created_tenant_is_a_directory_nobody_here_governs(fixture, outcome):
    """`ENTRA-AUTH-004`. What makes this a rule rather than a preference is where the
    created directory sits: not a resource this organisation can audit or apply
    policy to, but a peer, created with an organisational identity, invisible
    from the tenant that identity belongs to. Microsoft's reference records
    that restricting it leaves the Tenant Creator role working, so the
    remediation removes nobody's job.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-AUTH-004"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-authorization-policy-open-defaults", Outcome.FAIL),
        ("entra-authorization-policy-closed-defaults", Outcome.PASS),
        ("entra-global-administrators-healthy", Outcome.UNKNOWN),
    ],
)
def test_an_address_in_a_verified_domain_is_a_second_door(fixture, outcome):
    """`ENTRA-AUTH-005`. The setting creates MEMBERS, not guests, and that is
    why it is read separately from the invitation controls: an organisation
    that restricted who may invite has not restricted this. Microsoft states it
    is company-wide across every verified domain, so the reach of the finding
    is the whole directory rather than one domain somebody remembers.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-AUTH-005"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-authorization-policy-open-defaults", Outcome.FAIL),
        ("entra-authorization-policy-closed-defaults", Outcome.PASS),
        ("entra-global-administrators-healthy", Outcome.UNKNOWN),
    ],
)
def test_the_legacy_endpoint_is_the_finding_not_the_module(fixture, outcome):
    """`ENTRA-AUTH-006`. Microsoft's own sentence is what makes this worth
    checking: blocking the module "also disables user-based access to the
    legacy service endpoint" and "doesn't affect Microsoft Entra Connect or
    Microsoft Graph". The first half is the exposure and the second half is why
    closing it is usually available.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-AUTH-006"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-authorization-policy-open-defaults", Outcome.FAIL),
        ("entra-authorization-policy-closed-defaults", Outcome.FAIL),
        ("entra-authorization-policy-guests-as-members", Outcome.FAIL),
        ("entra-authorization-policy-future-invitations", Outcome.FAIL),
        ("entra-authorization-policy-restrained", Outcome.PASS),
        ("entra-authorization-policy-directory-unreadable", Outcome.PASS),
        ("entra-authorization-policy-consent-verified-publishers", Outcome.PASS),
        ("entra-authorization-policy-consent-custom", Outcome.UNKNOWN),
        ("entra-authorization-policy-closed-defaults-refused", Outcome.UNKNOWN),
        ("entra-global-administrators-healthy", Outcome.UNKNOWN),
    ],
)
def test_consent_to_any_application_is_what_consent_phishing_needs(fixture, outcome):
    """`ENTRA-AUTH-007`. Under "Allow user consent for apps" any user may grant
    any application every permission that does not need an administrator, and
    the permissions consent phishing asks for are among them.

    The closed-defaults tenant fails: it closed self-service sign-up, the
    legacy module and the guest role, and left consent open, because each is
    its own setting. Consent limited to verified publishers passes by a
    restriction, not by an empty list. A custom policy is written in the
    policy, which the collection does not read, so it is `unknown`, and a
    refused policy is `unknown` too, never a pass.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-AUTH-007"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-authorization-policy-open-defaults", Outcome.FAIL),
        ("entra-authorization-policy-closed-defaults", Outcome.FAIL),
        ("entra-authorization-policy-guests-as-members", Outcome.FAIL),
        ("entra-authorization-policy-restrained", Outcome.PASS),
        ("entra-authorization-policy-directory-unreadable", Outcome.PASS),
        ("entra-authorization-policy-closed-defaults-refused", Outcome.UNKNOWN),
        ("entra-global-administrators-healthy", Outcome.UNKNOWN),
    ],
)
def test_a_registration_is_an_identity_its_creator_owns(fixture, outcome):
    """`ENTRA-AUTH-008`. Registering an application creates an identity with
    credentials, and the user who registered it owns it. Microsoft's guidance
    writes the target as this property: `allowedToCreateApps = false`.

    The closed-defaults tenant fails: it closed self-service sign-up, the
    legacy module and the guest role, and left registration open, because each
    is its own setting. A policy that was refused is not read as closed: it is
    `unknown`, and never a pass.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-AUTH-008"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-authorization-policy-open-defaults", Outcome.FAIL),
        ("entra-authorization-policy-closed-defaults", Outcome.FAIL),
        ("entra-authorization-policy-guests-as-members", Outcome.FAIL),
        ("entra-authorization-policy-directory-unreadable", Outcome.FAIL),
        ("entra-authorization-policy-restrained", Outcome.PASS),
        ("entra-authorization-policy-closed-defaults-refused", Outcome.UNKNOWN),
        ("entra-global-administrators-healthy", Outcome.UNKNOWN),
    ],
)
def test_a_key_its_owner_can_read_is_a_key_their_password_can_read(fixture, outcome):
    """`ENTRA-AUTH-009`. A BitLocker recovery key unlocks the drive without the
    TPM or PIN that guards it, and by default the registered owner of a device
    can read its keys with nothing more than the default user role, so anybody
    signed in as them can as well.

    The directory-unreadable tenant fails: it closed application and tenant
    creation and left key self-service open, because each is its own setting.
    A refused policy is not read as closed: it is `unknown`, never a pass.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-AUTH-009"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-authorization-policy-guests-as-members", Outcome.FAIL),
        ("entra-authorization-policy-open-defaults", Outcome.PASS),
        ("entra-authorization-policy-closed-defaults", Outcome.PASS),
        ("entra-global-administrators-healthy", Outcome.UNKNOWN),
    ],
)
def test_a_guest_holding_the_member_role_is_not_a_guest(fixture, outcome):
    """`ENTRA-GUEST-001`. Microsoft publishes a closed set of three templates,
    and the finding is which of the three. `User` is not a permissive guest
    role: it is the member role, and a directory holding it has decided that
    being invited and being employed read the organisation on the same terms.
    Most tenants holding it did not decide that -- they inherited it.

    The default, `Guest User`, passes here. A pass is not a statement that the
    guest reach is right; it is a statement that it is narrower than a
    member's.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-GUEST-001"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-authentication-methods-sms-enabled", Outcome.FAIL),
        ("entra-authentication-methods-premigration", Outcome.FAIL),
        ("entra-authentication-methods-voice-enabled", Outcome.PASS),
        ("entra-authentication-methods-telephony-off", Outcome.PASS),
        ("entra-authentication-methods-states-absent", Outcome.UNKNOWN),
        ("entra-authentication-methods-refused", Outcome.UNKNOWN),
    ],
)
def test_sms_is_a_method_with_a_published_end_date(fixture, outcome):
    """`ENTRA-METHOD-001`. Not a preference between methods.

    Microsoft has put a date on this one: telecom delivery it provides for SMS
    and voice is retired from 1 February 2027, and "SMS and voice are no longer
    positioned as secure authentication methods". A tenant reading `enabled`
    here is reading a value whose meaning expires, which is exactly the case
    this engine's source hierarchy says an announced change is a source of a
    rule rather than an afterthought to one.

    THE VOICE FIXTURE PASSES HERE, and that pairing is the point of splitting
    the two: a tenant with voice on and SMS off is a real configuration, and a
    single rule reporting `one of them is on` would have hidden which.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-METHOD-001"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-authentication-methods-voice-enabled", Outcome.FAIL),
        ("entra-authentication-methods-premigration", Outcome.FAIL),
        ("entra-authentication-methods-sms-enabled", Outcome.PASS),
        ("entra-authentication-methods-telephony-off", Outcome.PASS),
        ("entra-authentication-methods-states-absent", Outcome.UNKNOWN),
        ("entra-authentication-methods-refused", Outcome.UNKNOWN),
    ],
)
def test_voice_is_the_other_half_and_answers_separately(fixture, outcome):
    """`ENTRA-METHOD-002`. The mirror of the rule above, and it has to be.

    `states-absent` is the fixture that matters most: the configurations did
    not arrive, and Microsoft documents them as expanded automatically on this
    read. So their absence is a response this engine did not understand, and
    writing `disabled` would have turned a collector's bad day into a clean
    result on the read that decides whether a second factor can be intercepted.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-METHOD-002"), evidence(fixture)).outcome is outcome


@pytest.mark.parametrize(
    "fixture,outcome",
    [
        ("entra-authentication-methods-premigration", Outcome.FAIL),
        ("entra-authentication-methods-migration-in-progress", Outcome.PASS),
        ("entra-authentication-methods-telephony-off", Outcome.PASS),
        ("entra-authentication-methods-migration-state-absent", Outcome.UNKNOWN),
        ("entra-authentication-methods-future-migration-state", Outcome.UNKNOWN),
        ("entra-authentication-methods-refused", Outcome.UNKNOWN),
    ],
)
def test_which_policy_governs_is_a_prior_question_to_what_it_says(fixture, outcome):
    """`ENTRA-METHOD-003`. A deprecation whose date has already passed.

    Microsoft stopped allowing authentication methods to be managed in the
    legacy MFA and SSPR policies on 30 September 2025, and in `preMigration`
    those legacy settings are still what the tenant is governed by. The
    settings are in force and out of reach at the same time.

    `preMigration` as the service's schema declares it. The rule and this
    fixture both once used `premigration`, the reference page's spelling, so
    the test passed while the rule could fail no tenant.

    `migration-in-progress` passes. The intermediate state applies the
    authentication methods policy to sign-in and password reset while the
    legacy settings are still respected, which is what makes the change safe to
    stage -- so it is a tenant that has started, not one that has not.

    `future-migration-state` is a state added after the ones this read asks
    for, which Graph names `unknownFutureValue`. It is not `preMigration`, and
    that settles nothing: it once passed here for exactly that reason.
    """
    from conftest import rule

    assert evaluate_rule(rule("ENTRA-METHOD-003"), evidence(fixture)).outcome is outcome
