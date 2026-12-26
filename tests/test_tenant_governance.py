"""The directory's own settings: what a refused read of one of them becomes.

Nothing here reaches a tenant. The transport is a function in this file, and it
answers with shapes Microsoft's reference documents or with the refusal Graph
documents for a permission the identity does not hold.

THE ONE THING THESE TESTS EXIST FOR: a refused read of one of the tenant's own
policies must reach the rules over that policy, and make them answer `unknown`.
It was filed under the tenant, a resource no rule over a policy is evaluated
against, so every rule over the refused area simply did not run. The packaged
fixtures had been written by hand in the shape the rules needed, which is why
no test noticed: they described a collector that did not exist.
"""

from __future__ import annotations

import base64
import json

import pytest

from m365_governance import registry, tenant_governance
from m365_governance.engine import evaluate
from m365_governance.graph import GraphReader
from m365_governance.identity import key
from m365_governance.loader import load_rules
from m365_governance.resources import packaged
from m365_governance.results import Outcome
from m365_governance.validator import validate_evidence_document

TENANT = "https://contoso-admin.sharepoint.com"
HOST = "contoso.sharepoint.com"
AT = "2026-12-26T09:00:00Z"

RULES = [loaded.data for loaded in load_rules(packaged("rules"))]
SCHEMAS = registry.SchemaRegistry.load(packaged("schemas"))

#: The body Graph documents for an identity that lacks the permission.
DENIED = json.dumps(
    {
        "error": {
            "code": "Authorization_RequestDenied",
            "message": "Insufficient privileges to complete the operation.",
        }
    }
)

#: (area, the path marker the transport refuses, the resource it describes)
AREAS = [
    ("authorization-policy", "authorizationPolicy", "authorization-policy"),
    (
        "authentication-methods-policy",
        "authenticationMethodsPolicy",
        "authentication-methods-policy",
    ),
    ("global-administrators", "roleAssignments", "privileged-role-summary"),
]


def _token() -> str:
    body = {"tid": "c0ffee00-0000-4000-8000-000000000001", "roles": ["x"]}
    payload = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
    return f"header.{payload}.signature"


def _transport(
    refuses: str | None = None,
    *,
    policy: dict | None = None,
    methods: dict | None = None,
):
    """Each surface answered once, in its documented shape, unless refused.

    `policy` and `methods` add properties to the authorization policy and the
    authentication methods policy the stand-in answers with.
    """

    def transport(url, _token):
        if refuses and refuses in url:
            return (403, DENIED, {})
        if "roleAssignments" in url:
            assignment = {"id": "a-1", "principalId": "user-1", "directoryScopeId": "/"}
            return (200, json.dumps({"value": [assignment]}), {})
        if "/users/" in url:
            principal = {"id": "user-1", "onPremisesSyncEnabled": None}
            return (200, json.dumps(principal), {})
        if "authorizationPolicy" in url:
            body = {"id": "authorizationPolicy", **(policy or {})}
            return (200, json.dumps(body), {})
        if "authenticationMethodsPolicy" in url:
            body = {
                "id": "authenticationMethodsPolicy",
                "policyMigrationState": "migrationComplete",
                "authenticationMethodConfigurations": [],
                **(methods or {}),
            }
            return (200, json.dumps(body), {})
        raise AssertionError(f"the collector asked for something unplanned: {url}")

    return transport


def _collect(refuses: str | None = None, **answers) -> list[dict]:
    reader = GraphReader(
        _token(), transport=_transport(refuses, **answers), sleep=lambda _: None
    )
    return tenant_governance.collect(reader, TENANT, AT).documents


def _of(documents: list[dict], resource_type: str) -> list[dict]:
    return [d for d in documents if d["resource"]["type"] == resource_type]


@pytest.mark.parametrize("area,refuses,resource_type", AREAS)
def test_a_refused_policy_is_filed_as_that_policy(area, refuses, resource_type):
    documents = _collect(refuses)

    (refused,) = _of(documents, resource_type)
    assert refused["resource"]["native_id"] == HOST
    family = refused["facts"][area.replace("-", "_")]
    assert family["state"] == "permission-denied"
    assert "Insufficient privileges" in family["detail"]
    assert not _of(documents, "tenant"), "a refusal was filed under the tenant again"


@pytest.mark.parametrize("area,refuses,resource_type", AREAS)
def test_every_rule_over_a_refused_policy_runs_and_answers_unknown(
    area, refuses, resource_type
):
    """Through `evaluate`, which picks rules by resource type: the path a run
    takes, and the one a refusal filed under the tenant never reached."""
    (refused,) = _of(_collect(refuses), resource_type)
    over = {
        r["id"]
        for r in RULES
        if r["resource_type"] == resource_type and r["service"] == "entra"
    }
    assert over, f"no rule decides from {resource_type}, so this proves nothing"

    results = {r.rule_id: r.outcome for r in evaluate(RULES, refused).results}

    assert set(results) == over
    assert set(results.values()) == {Outcome.UNKNOWN}


@pytest.mark.parametrize("area,refuses,resource_type", AREAS)
def test_a_refused_read_and_a_completed_one_describe_the_same_resource(
    area, refuses, resource_type
):
    """A comparison of two runs then reports one resource whose facts were not
    read, rather than a policy gone and a tenant arrived."""
    (read,) = _of(_collect(), resource_type)
    (refused,) = _of(_collect(refuses), resource_type)

    assert key(refused["resource"]) == key(read["resource"])
    assert refused["resource"]["display_name"] == read["resource"]["display_name"]


# ---------------------------------------------------------------------------
# a principal nobody read is not nobody
# ---------------------------------------------------------------------------


def _principals(**answers):
    """A collection whose Global Administrator assignments point at these.

    Each answer is what the principal read returns: `True` or `None` as
    `onPremisesSyncEnabled`, `"absent"` for the property not returned,
    `"service-principal"` for the `404` a non-user gives, or `"refused"`.
    """
    assignments = [
        {"id": f"a-{n}", "principalId": principal, "directoryScopeId": "/"}
        for n, principal in enumerate(answers)
    ]

    def transport(url, _token):
        if "roleAssignments" in url:
            return (200, json.dumps({"value": assignments}), {})
        if "/users/" in url:
            principal = url.split("/users/")[1].split("?")[0]
            answer = answers[principal]
            if answer == "refused":
                return (403, DENIED, {})
            if answer == "service-principal":
                return (
                    404,
                    json.dumps({"error": {"code": "Request_ResourceNotFound"}}),
                    {},
                )
            body = {"id": principal}
            if answer != "absent":
                body["onPremisesSyncEnabled"] = answer
            return (200, json.dumps(body), {})
        return _transport()(url, _token)

    reader = GraphReader(_token(), transport=transport, sleep=lambda _: None)
    documents = tenant_governance.collect(reader, TENANT, AT).documents
    (summary,) = _of(documents, "privileged-role-summary")
    return summary


def _outcome(rule_id: str, document: dict) -> Outcome:
    (result,) = [r for r in evaluate(RULES, document).results if r.rule_id == rule_id]
    return result.outcome


def test_a_refused_principal_leaves_the_area_read_in_part():
    summary = _principals(synced_one=True, unread_one="refused")

    coverage = summary["coverage"]
    assert "global_administrators" not in coverage["completed"]
    in_part = coverage["unavailable"]["global_administrators"]
    assert in_part["state"] == "partial"
    assert "User.Read.All" in in_part["detail"]
    facts = summary["facts"]["global_administrators"]
    assert facts["principals_not_read"]["value"] == 1
    assert (facts["user_assignments"]["state"], facts["user_assignments"]["value"]) == (
        "partial",
        1,
    )
    assert facts["cloud_only"]["state"] == "partial"
    # No principal is written down, the one that was refused included.
    assert "unread_one" not in json.dumps(summary)
    assert "synced_one" not in json.dumps(summary)


def test_every_principal_read_is_still_read_whole():
    summary = _principals(one=None, two=True, three="service-principal")

    assert "global_administrators" in summary["coverage"]["completed"]
    facts = summary["facts"]["global_administrators"]
    assert {name: fact["state"] for name, fact in facts.items()} == {
        name: "observed" for name in facts
    }
    assert facts["cloud_only"]["value"] == 1
    assert facts["principals_not_read"]["value"] == 0


@pytest.mark.parametrize(
    "answers,outcome",
    [
        # Read whole: the rule decides as it always did.
        ({"one": True, "two": True}, Outcome.FAIL),
        ({"one": None, "two": True}, Outcome.PASS),
        ({"one": "service-principal"}, Outcome.NOT_APPLICABLE),
        # One cloud-only account read settles it, whatever the rest are.
        ({"one": None, "two": "refused"}, Outcome.PASS),
        # Synchronised accounts read beside one nobody read: not every account.
        ({"one": True, "two": "refused"}, Outcome.UNKNOWN),
        ({"one": True, "two": "absent"}, Outcome.UNKNOWN),
        # Nobody read is not nobody there.
        ({"one": "refused", "two": "refused"}, Outcome.UNKNOWN),
    ],
)
def test_the_origin_rule_never_concludes_about_an_account_nobody_read(answers, outcome):
    assert _outcome("ENTRA-ROLE-003", _principals(**answers)) is outcome


def test_the_rules_that_count_assignments_still_decide_when_principals_are_refused():
    """The assignments themselves were read whole; only who holds them was not."""
    summary = _principals(one="refused", two="refused")

    assert _outcome("ENTRA-ROLE-001", summary) is Outcome.PASS
    assert _outcome("ENTRA-ROLE-002", summary) is Outcome.PASS


# ---------------------------------------------------------------------------
# a member this read did not ask for
# ---------------------------------------------------------------------------

#: (property, the policy it is on, family, fact, the rule over it, resource type,
#: the member that rule fails on)
FUTURE = [
    (
        "allowInvitesFrom",
        "policy",
        "authorization_policy",
        "guest_invitations_from",
        "ENTRA-AUTH-001",
        "authorization-policy",
        "everyone",
    ),
    (
        "policyMigrationState",
        "methods",
        "authentication_methods_policy",
        "policy_migration_state",
        "ENTRA-METHOD-003",
        "authentication-methods-policy",
        "preMigration",
    ),
]


@pytest.mark.parametrize("prop,on,family,fact,rule_id,resource_type,failing", FUTURE)
def test_a_member_this_read_did_not_ask_for_is_not_a_value(
    prop, on, family, fact, rule_id, resource_type, failing
):
    """`unknownFutureValue` is what Graph answers for a member added to an
    evolvable enumeration after the ones a request asks for. Both rules compared
    it with the one member they fail on, found it was not that one, and passed
    a tenant whose setting nobody read."""
    (document,) = _of(_collect(**{on: {prop: "unknownFutureValue"}}), resource_type)

    recorded = document["facts"][family][fact]
    assert recorded["state"] == "partial"
    assert "value" not in recorded
    assert recorded["raw"] == {"field": prop, "value": "unknownFutureValue"}
    assert validate_evidence_document(document, SCHEMAS) == []
    assert _outcome(rule_id, document) is Outcome.UNKNOWN


@pytest.mark.parametrize("prop,on,family,fact,rule_id,resource_type,failing", FUTURE)
def test_the_member_each_rule_is_written_against_still_decides_it(
    prop, on, family, fact, rule_id, resource_type, failing
):
    """The same read, answering the member the rule fails on, so the `unknown`
    above comes from the sentinel and not from the stand-in."""
    (document,) = _of(_collect(**{on: {prop: failing}}), resource_type)

    assert document["facts"][family][fact]["state"] == "observed"
    assert _outcome(rule_id, document) is Outcome.FAIL


# ---------------------------------------------------------------------------
# what users may consent to
# ---------------------------------------------------------------------------

SELF = "ManagePermissionGrantsForSelf."
OWNED = "ManagePermissionGrantsForOwnedResource."


def _consent(permissions: dict) -> dict:
    """The authorization policy, read with this default user role."""
    (document,) = _of(
        _collect(policy={"defaultUserRolePermissions": permissions}),
        "authorization-policy",
    )
    return document


def _assigned(*entries) -> dict:
    return {"permissionGrantPoliciesAssigned": list(entries)}


@pytest.mark.parametrize(
    "assigned,unrestricted",
    [
        ([SELF + "microsoft-user-default-legacy"], True),
        # Microsoft's pages write the prefix in both cases.
        (["managePermissionGrantsForSelf.microsoft-user-default-legacy"], True),
        # Each policy is evaluated separately and one is enough to consent.
        (
            [
                SELF + "microsoft-user-default-low",
                SELF + "microsoft-user-default-legacy",
            ],
            True,
        ),
        ([SELF + "contoso-user-consent", SELF + "microsoft-user-default-legacy"], True),
        ([SELF + "microsoft-user-default-low", OWNED + "DeveloperConsent"], False),
        ([SELF + "microsoft-user-default-recommended"], False),
        ([SELF + "microsoft-user-default-allow-consent-apps"], False),
        ([SELF + "microsoft-user-allow-default-consent-apps"], False),
        # Consent off, and the consent developers give for their own apps kept.
        ([OWNED + "DeveloperConsent"], False),
        ([], False),
    ],
)
def test_what_users_may_consent_to_is_read_from_the_policies_assigned(
    assigned, unrestricted
):
    document = _consent(_assigned(*assigned))

    recorded = document["facts"]["authorization_policy"]["user_consent_unrestricted"]
    assert (recorded["state"], recorded["value"]) == ("observed", unrestricted)
    assert recorded["raw"] == {
        "field": "permissionGrantPoliciesAssigned",
        "value": assigned,
    }
    assert validate_evidence_document(document, SCHEMAS) == []
    expected = Outcome.FAIL if unrestricted else Outcome.PASS
    assert _outcome("ENTRA-AUTH-007", document) is expected


@pytest.mark.parametrize(
    "assigned",
    [
        [SELF + "contoso-user-consent"],
        [SELF + "microsoft-user-default-low", SELF + "contoso-user-consent"],
        # A kind of assignment Microsoft has not documented is neither.
        ["ManagePermissionGrantsForEveryone.contoso"],
    ],
)
def test_a_consent_policy_this_engine_does_not_know_is_not_a_restriction(assigned):
    """A custom policy may admit anything the legacy one does. What it admits
    is written in the policy, which this read does not make, so the policy is
    named and the rule does not conclude."""
    document = _consent(_assigned(*assigned))

    recorded = document["facts"]["authorization_policy"]["user_consent_unrestricted"]
    assert recorded["state"] == "partial"
    assert "value" not in recorded
    assert f"`{assigned[-1]}`" in recorded["detail"]
    assert validate_evidence_document(document, SCHEMAS) == []
    assert _outcome("ENTRA-AUTH-007", document) is Outcome.UNKNOWN


@pytest.mark.parametrize(
    "permissions,state,outcome",
    [
        ({}, "missing", Outcome.UNKNOWN),
        (
            {"permissionGrantPoliciesAssigned": SELF + "microsoft-user-default-low"},
            "missing",
            Outcome.UNKNOWN,
        ),
        (_assigned(SELF + "microsoft-user-default-low", 7), "invalid", None),
    ],
)
def test_consent_policies_not_read_as_a_list_of_names_are_not_a_pass(
    permissions, state, outcome
):
    document = _consent(permissions)

    recorded = document["facts"]["authorization_policy"]["user_consent_unrestricted"]
    assert recorded["state"] == state
    assert "value" not in recorded
    assert validate_evidence_document(document, SCHEMAS) == []
    assert _outcome("ENTRA-AUTH-007", document) is (outcome or Outcome.INVALID_EVIDENCE)
