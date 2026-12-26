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

from m365_governance import tenant_governance
from m365_governance.engine import evaluate
from m365_governance.graph import GraphReader
from m365_governance.identity import key
from m365_governance.loader import load_rules
from m365_governance.resources import packaged
from m365_governance.results import Outcome

TENANT = "https://contoso-admin.sharepoint.com"
HOST = "contoso.sharepoint.com"
AT = "2026-12-26T09:00:00Z"

RULES = [loaded.data for loaded in load_rules(packaged("rules"))]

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


def _transport(refuses: str | None = None):
    """Each surface answered once, in its documented shape, unless refused."""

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
            return (200, json.dumps({"id": "authorizationPolicy"}), {})
        if "authenticationMethodsPolicy" in url:
            body = {
                "id": "authenticationMethodsPolicy",
                "policyMigrationState": "migrationComplete",
                "authenticationMethodConfigurations": [],
            }
            return (200, json.dumps(body), {})
        raise AssertionError(f"the collector asked for something unplanned: {url}")

    return transport


def _collect(refuses: str | None = None) -> list[dict]:
    reader = GraphReader(_token(), transport=_transport(refuses), sleep=lambda _: None)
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
