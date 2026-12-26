"""The access record: what each kind of sign-in needs, per collection.

One list of permissions per collection described two identities, and under
SharePoint it said `Sites.Read.All`, which PnP declares only for an
application, and for some of those reads only.
These hold the record to its own vocabulary, the scopes the engine asks for
to the record, the runs it shows to the proof registry, and the manifest, the
plan and `collector describe` to the record.
"""

from __future__ import annotations

import copy
import json

import pytest
from jsonschema import Draft202012Validator

from m365_governance import access, capabilities, live_proof
from m365_governance.cli import main
from m365_governance.collecting import SLICES
from m365_governance.loader import load_json
from m365_governance.resources import packaged

RECORD = json.loads(access.RECORD.read_text(encoding="utf-8"))


def test_the_record_holds_its_own_vocabulary():
    assert access.problems(RECORD) == []


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (lambda c: c.pop("sites"), "sites: no cell for this collection"),
        (lambda c: c.update(nowhere=c["groups"]), "nowhere: no collection of that"),
        (lambda c: c["sites"].pop("application"), "sites: needs exactly delegated"),
        # An admitted gap is not a guess with a label on it.
        (
            lambda c: c["owners"]["delegated"]["permissions"].append(
                "Office 365 SharePoint Online: AllSites.Read"
            ),
            "owners delegated: `not-established` names a permission",
        ),
        (
            lambda c: c["sites"]["delegated"].update(sources=[]),
            "sites delegated: `documented` names no source",
        ),
        # A permission without its resource is the name SharePoint and
        # Microsoft Graph both publish.
        (
            lambda c: c["sites"]["application"].update(
                permissions=["Sites.FullControl.All"]
            ),
            "is not `RESOURCE: PERMISSION`",
        ),
        (
            lambda c: c["guests"]["delegated"].update(gap=""),
            "`partly-documented` says nothing about the rest",
        ),
        (
            lambda c: c["sites"]["delegated"]["sources"].append("http://example.com"),
            "is not an https address",
        ),
        (
            lambda c: c["sites"]["application"].update(
                requirement="not-supported", permissions=[], roles=[]
            ),
            "`not-supported` for a sign-in this engine makes",
        ),
        (
            lambda c: c["licensing"]["application"].update(
                requirement="not-established"
            ),
            "makes no application sign-in for it",
        ),
    ],
)
def test_a_record_that_breaks_its_vocabulary_is_refused(change, said):
    document = copy.deepcopy(RECORD)
    change(document["collections"])
    found = access.problems(document)
    assert any(said in problem for problem in found), found


@pytest.mark.parametrize(
    ("field", "value"),
    [
        # Read as a list, a string is its letters, and each letter was checked.
        ("permissions", "Office 365 SharePoint Online: AllSites.FullControl"),
        ("roles", "SharePoint Administrator"),
        ("sources", None),
        ("roles", [""]),
        ("sources", [3]),
    ],
)
def test_a_cell_list_that_is_not_a_list_of_text_is_refused(field, value):
    document = copy.deepcopy(RECORD)
    document["collections"]["sites"]["delegated"][field] = value
    found = access.problems(document)
    assert f"sites delegated: `{field}` is not a list of text" in found, found


def test_a_record_that_is_not_an_object_is_refused():
    assert access.problems([]) == ["the record is not an object"]
    assert "`checked` is not a date" in access.problems({**RECORD, "checked": 20261226})


def test_a_reader_cannot_change_the_record_for_the_next_one():
    """The record is read once and kept, so a cell handed out is a copy."""
    access.cell("sites", "delegated")["permissions"].append(
        "Microsoft Graph: User.Read"
    )
    access.published("sites")["delegated"]["roles"].clear()
    assert (
        access.cell("sites", "delegated") == RECORD["collections"]["sites"]["delegated"]
    )


def test_one_list_names_a_permission_only_where_every_kind_agrees():
    """Least privilege as a source establishes it, which the single list has
    always meant, is one list only where every kind of sign-in the engine makes
    is documented with the same permissions. Merged, two kinds give a list
    that neither holds."""
    assert access.flat("groups") == ["GroupMember.Read.All"]
    assert access.flat("conditional-access") == ["Policy.Read.All"]
    # The engine signs only a person in for licensing, so the person's cell is
    # the collection's.
    assert access.flat("licensing") == access.names(
        access.cell("licensing", "delegated")
    )
    # Both documented, with different permissions on different resources.
    assert access.flat("sites") == ["not-established"]
    assert access.flat("forwarding") == ["not-established"]
    # Both documented, and a person is asked for one more than an application.
    assert access.flat("tenant-governance") == ["not-established"]
    # One kind documented and the other only partly.
    assert access.flat("guests") == ["not-established"]
    assert access.flat("owners") == ["not-established"]


def test_a_broken_record_is_never_published(tmp_path, monkeypatch):
    """Fail closed: a manifest published from a broken record publishes the
    break."""
    document = copy.deepcopy(RECORD)
    document["collections"].pop("sites")
    path = tmp_path / "access.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    monkeypatch.setattr(access, "RECORD", path)
    access._record.cache_clear()
    try:
        with pytest.raises(access.Invalid, match="sites: no cell"):
            access.published("groups")
    finally:
        access._record.cache_clear()


def test_the_scopes_the_engine_asks_a_person_for_are_the_delegated_cell():
    """The Graph collectors and licensing ask for scopes by name. Those are
    the delegated cell's, on Microsoft Graph, in the same order, so what a
    person is asked to consent to and what the record says they need cannot
    come apart."""
    asking = {name for name, chosen in SLICES.items() if chosen.permissions}
    graph = {name for name, chosen in SLICES.items() if chosen.source == "graph"}
    assert asking == graph | {"licensing"}
    for name in asking:
        found = access.cell(name, "delegated")
        assert access.names(found) == list(SLICES[name].permissions), name
        assert all(p.startswith("Microsoft Graph: ") for p in found["permissions"])


def test_a_collection_that_asks_for_no_scope_declares_none():
    """The SharePoint and Exchange collectors name no scope when a person
    signs in. They declared `Sites.Read.All`, `Sites.FullControl.All` and
    `Exchange.ManageAsApp` beside the collection, for no sign-in in
    particular, and the first was given by no source."""
    for name, chosen in SLICES.items():
        if chosen.source == "powershell" and name != "licensing":
            assert chosen.permissions == (), name


def test_every_proof_record_is_one_kind_of_sign_in_or_the_other():
    """A run whose sign-in nobody could place would vanish from both cells."""
    for record in live_proof.records():
        assert access.kind_of(record["identity_kind"]) in access.KINDS, record


def test_the_runs_a_cell_shows_are_the_proof_registrys():
    for name in SLICES:
        for kind in access.KINDS:
            made = sorted(
                record["observed_at"]
                for record in live_proof.records(name)
                if access.kind_of(record["identity_kind"]) == kind
                and record["stages"]["acquisition"] == "proven"
            )
            shown = [run["observed_at"] for run in access.observed(name, kind)]
            assert shown == made, (name, kind)


def test_a_run_without_authorization_says_so_where_it_is_shown():
    """The breach travels with the observation, never beside it."""
    assert access.observed("licensing", "delegated") == [
        {
            "observed_at": "2026-08-22",
            "authorization": "not-authorized-for-the-connection-step",
        }
    ]
    # The engine makes no application sign-in for licensing, and no run is
    # shown under a sign-in it does not make.
    assert access.observed("licensing", "application") == []


def test_a_read_that_was_refused_or_only_attempted_is_not_a_run():
    """The spfx refusal of 2026-08-08 was a read this collector does not make,
    and the conditional-access read of 2026-08-17 was attempted."""
    assert "2026-08-08" not in [
        run["observed_at"] for run in access.observed("spfx", "delegated")
    ]
    assert access.observed("conditional-access", "application") == [
        {"observed_at": "2026-08-24"}
    ]


def test_the_manifest_publishes_every_cell_with_its_runs():
    manifest = capabilities.manifest()
    for capability in manifest["capabilities"]:
        name = capability["name"]
        published = capability["collector"]["access"]
        assert published == access.published(name)
        assert published["delegated"]["signs_in_through"] == (
            SLICES[name].delegated_through or access.REGISTRATION
        )
        assert "signs_in_through" not in published["application"]


def test_no_sharepoint_collection_is_published_as_needing_sites_read_all():
    """Removing a false claim needs no authority. It was one list for both
    kinds of sign-in, PnP declares it only for an application and for some of
    these reads only, and an application holding it alone was refused two of
    them, the tenant's sites and its sharing settings."""
    for capability in capabilities.manifest()["capabilities"]:
        assert "Sites.Read.All" not in capability["collector"]["permissions"]


def test_the_contract_refuses_a_cell_that_breaks_the_vocabulary():
    schema = load_json(packaged("schemas") / "capability-manifest.schema.json")
    validator = Draft202012Validator(schema)
    document = capabilities.manifest()
    assert not list(validator.iter_errors(document))

    def broken(change) -> list:
        copied = copy.deepcopy(document)
        owners = next(c for c in copied["capabilities"] if c["name"] == "owners")
        change(owners["collector"]["access"])
        return list(validator.iter_errors(copied))

    # Listed under `not-established`, it is a permission somebody grants.
    assert broken(
        lambda a: a["delegated"]["permissions"].append(
            "Office 365 SharePoint Online: AllSites.Read"
        )
    )
    # A person's sign-in is never `not-supported`: the engine always makes it.
    assert broken(lambda a: a["delegated"].update(requirement="not-supported"))
    assert broken(lambda a: a["application"]["permissions"].append("Sites.Read.All"))
    assert broken(lambda a: a["delegated"].pop("signs_in_through"))


def test_collector_describe_says_what_each_sign_in_needs_and_where(capsys):
    assert main(["collector", "describe", "forwarding"]) == 0
    out = capsys.readouterr().out
    assert "Person       as View-Only Organization Management, or Global Reader" in out
    assert "through the ExchangeOnlineManagement module's own application" in out
    assert "Application  Office 365 Exchange Online Exchange.ManageAsApp" in out
    assert (
        "https://learn.microsoft.com/powershell/exchange/app-only-auth-powershell-v2"
        in out
    )
    assert f"read {access.checked()}" in out


def test_the_help_of_a_read_says_what_each_kind_of_sign_in_needs(capsys):
    """One `Permissions` line described two identities. The help of each read
    prints the cell for each, from the access record the manifest publishes."""
    assert main(["spo", "site", "list", "--help"]) == 0
    out = capsys.readouterr().out
    assert (
        f"  {'Person':<13}{access.summary(access.cell('sites', 'delegated'))}\n" in out
    )
    assert (
        f"  {'Application':<13}"
        f"{access.summary(access.cell('sites', 'application'))}\n" in out
    )
    assert f"through {access.REGISTRATION}" in out
    assert "  Permissions  " not in out


def test_a_cell_reads_with_its_resource_and_its_roles_as_alternatives():
    assert access.summary(access.cell("sites", "delegated")) == (
        "Office 365 SharePoint Online AllSites.FullControl; as SharePoint Administrator"
    )
    assert access.summary(access.cell("owners", "application")) == "not-established"
    assert access.summary(access.cell("licensing", "application")) == "not-supported"
    assert access.summary(access.cell("guests", "delegated")).endswith(
        "(partly-documented)"
    )
