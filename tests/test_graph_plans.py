"""A dry run prints the requests a collection sends, and nothing else.

Every Graph collector declares `PLAN`: the requests it makes, `{id}` standing
for one per item. The dry run prints it, and the tests below hold it to what
a collection actually asks a stand-in service, so the plan a person approves
and the run that happens cannot come apart again. They had: four of the six
collectors had no plan the dry run could read, and the fifth left out a read.

Nothing here reaches a directory. The service is a function in this file.
"""

from __future__ import annotations

import base64
import json
import re
from urllib.parse import unquote

import pytest

from m365_governance.cli import GRAPH_SLICES, main
from m365_governance.collecting import SLICES
from m365_governance.graph import GraphReader, least_privilege

TENANT = "https://contoso-admin.sharepoint.com"
AT = "2026-11-12T10:00:00Z"


def _token() -> str:
    body = {"tid": "c0ffee00-0000-4000-8000-000000000001", "roles": ["x"]}
    payload = base64.urlsafe_b64encode(json.dumps(body).encode()).decode().rstrip("=")
    return f"header.{payload}.signature"


def _transport():
    """One item per collection, carrying every identifier a collector follows."""
    asked: list[str] = []
    item = {
        "id": "item-1",
        "principalId": "principal-1",
        "@odata.type": "#microsoft.graph.user",
        "userType": "Guest",
        "groupTypes": ["Unified"],
    }

    def transport(url, _token):
        asked.append(url)
        path = url.split("/v1.0/", 1)[-1]
        if path.startswith(("policies/", "identity/conditionalAccess/policies/")):
            return (200, json.dumps({"id": "single"}), {})
        if re.match(r"users/[^?]+\?", path):
            return (200, json.dumps({"id": "principal-1"}), {})
        return (200, json.dumps({"value": [item]}), {})

    transport.asked = asked
    return transport


def _pattern(planned: str) -> re.Pattern:
    escaped = re.escape(unquote(planned)).replace(re.escape("{id}"), "[^/?]+")
    return re.compile(f"^{escaped}$")


@pytest.mark.parametrize("name", sorted(GRAPH_SLICES))
def test_every_request_a_collection_sends_is_in_its_plan(name):
    module = GRAPH_SLICES[name]
    transport = _transport()
    reader = GraphReader(_token(), transport=transport, sleep=lambda _: None)
    try:
        module.collect(reader, TENANT, AT)
    except TypeError:
        module.collect(reader, tenant_url=TENANT, observed_at=AT)
    patterns = [_pattern(p) for p in module.PLAN]
    sent = [unquote(url.split("/v1.0/", 1)[-1]) for url in transport.asked]
    assert sent, f"{name} sent nothing to the stand-in"
    for request in sent:
        assert any(p.match(request) for p in patterns), (
            f"{name} sent {request!r}, which its plan does not name"
        )


@pytest.mark.parametrize("name", sorted(GRAPH_SLICES))
def test_every_planned_request_is_one_a_collection_sends(name):
    """The other direction: a plan naming a read nobody makes misleads too."""
    module = GRAPH_SLICES[name]
    transport = _transport()
    reader = GraphReader(_token(), transport=transport, sleep=lambda _: None)
    try:
        module.collect(reader, TENANT, AT)
    except TypeError:
        module.collect(reader, tenant_url=TENANT, observed_at=AT)
    sent = [unquote(url.split("/v1.0/", 1)[-1]) for url in transport.asked]
    for planned in module.PLAN:
        assert any(_pattern(planned).match(request) for request in sent), (
            f"{name} plans {planned!r} and a collection never sent it"
        )


@pytest.mark.parametrize("name", sorted(GRAPH_SLICES))
def test_the_dry_run_prints_the_plan_and_reaches_nothing(name, capsys, monkeypatch):
    from m365_governance import graph

    def refuse(*_args, **_kwargs):
        raise AssertionError("a dry run reached the network")

    monkeypatch.setattr(graph, "_https", refuse)
    code = main(
        [
            "collect",
            name,
            "--client-id",
            "00000000-0000-4000-8000-000000000000",
            "--tenant-url",
            TENANT,
            "--dry-run",
        ]
    )
    out = capsys.readouterr().out
    assert code == 0
    for planned in GRAPH_SLICES[name].PLAN:
        assert f"GET {planned}" in out


# ---------------------------------------------------------------------------
# what each planned read needs, and whether the collector asks for it
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(GRAPH_SLICES))
def test_every_planned_read_has_its_least_privilege_recorded(name):
    """A refused read says what that read needs, so every read has an entry.

    Three planned surfaces had none, and a refusal of any of them sent its
    operator to `--help` for an answer the table could have given.
    """
    for planned in GRAPH_SLICES[name].PLAN:
        assert least_privilege(planned), f"{name}: nothing recorded for {planned}"


@pytest.mark.parametrize("name", sorted(GRAPH_SLICES))
def test_a_collector_asks_for_every_scope_its_reads_need(name):
    """A delegated sign-in requests the declared scopes and nothing else.

    `tenant-governance` declared three, and its principal probe needs a fourth,
    so a person signing in through the engine would have had every probe
    refused by the scope list the engine itself requested.
    """
    declared = set(SLICES[name].permissions)
    for planned in GRAPH_SLICES[name].PLAN:
        scope, _role = least_privilege(planned)
        assert scope in declared, f"{name} reads {planned} and never asks for {scope}"
