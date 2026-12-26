"""Which tenant the Exchange and licensing collectors are told, and how.

TWO DEFECTS, ONE ARGUMENT. Both collectors take a `-TenantHost`, and the
engine passed the raw `--tenant-url` into it. So
`https://contoso-admin.sharepoint.com` became the host, the native id and the
display name of every Exchange and licensing document, while the SharePoint
and Graph collections record `contoso.sharepoint.com` for the same tenant.

The Exchange collector also signed in as an application with that address as
`-Organization`. Microsoft documents that parameter as taking "the primary
.onmicrosoft.com domain of the organization", and no other value:

    https://learn.microsoft.com/powershell/module/exchangepowershell/connect-exchangeonline

Nothing here reaches a tenant: the collector runs as a dry run, and the one
PowerShell function is imported on its own.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from conftest import COLLECTORS
from m365_governance import collecting, running
from m365_governance.cli import main

ADMIN = "https://contoso-admin.sharepoint.com"
DIRECTORY = "9a1f0c7e-0000-4000-8000-00000000dead"
CLIENT = "00000000-0000-0000-0000-000000000000"


def _argv(name: str, **named) -> list[str]:
    return collecting.run_slice(
        name, client_id=CLIENT, output=Path("/nowhere"), dry_run=True, **named
    ).stdout.split()


@pytest.mark.parametrize("name", ["forwarding", "licensing"])
def test_a_collector_that_files_by_host_is_given_the_host(name):
    argv = _argv(name, tenant_url=ADMIN, period="D30")

    assert argv[argv.index("-TenantHost") + 1] == "contoso.sharepoint.com"


def test_a_collector_that_connects_is_still_given_the_address():
    """The SharePoint collector opens a session against the admin centre, so
    its address is not a host to be normalised."""
    argv = _argv("tenant-sharing", tenant_url=ADMIN)

    assert argv[argv.index("-TenantUrl") + 1] == ADMIN


@pytest.mark.parametrize(
    "tenant_id",
    [DIRECTORY, "contoso.com", "contoso.sharepoint.com", "contoso.onmicrosoft.us"],
)
def test_an_exchange_application_sign_in_refuses_what_is_not_the_domain(tenant_id):
    chosen = collecting.SLICES["forwarding"]

    problem = collecting.organization_problem(chosen, tenant_id, Path("app.pfx"))

    assert problem and ".onmicrosoft.com" in problem and tenant_id in problem


def test_the_domain_is_accepted_and_nothing_else_is_asked_of_other_slices():
    forwarding = collecting.SLICES["forwarding"]
    assert not collecting.organization_problem(
        forwarding, "contoso.onmicrosoft.com", Path("app.pfx")
    )
    # A delegated sign-in names no organisation: the person signing in does.
    assert not collecting.organization_problem(forwarding, None, None)
    # The SharePoint collector takes a directory id as readily as a domain.
    for name, chosen in collecting.SLICES.items():
        if name != "forwarding":
            assert not collecting.organization_problem(
                chosen, DIRECTORY, Path("app.pfx")
            ), name


def test_collect_refuses_before_any_process_starts(capsys, tmp_path):
    certificate = tmp_path / "app.pfx"
    certificate.write_bytes(b"not a certificate")

    code = main(
        [
            "collect",
            "forwarding",
            "--client-id",
            CLIENT,
            "--tenant-url",
            ADMIN,
            "--tenant-id",
            DIRECTORY,
            "--certificate-path",
            str(certificate),
            "--output",
            str(tmp_path / "out"),
            "--dry-run",
        ]
    )

    err = capsys.readouterr().err
    assert code == 2
    assert "refusing to run" in err and ".onmicrosoft.com" in err


def test_the_run_plan_says_it_will_not_attempt_it_and_attempts_the_rest():
    steps = running.plan(
        site_url=None,
        tenant_url=ADMIN,
        has_graph_token=True,
        tenant_id=DIRECTORY,
        certificate=True,
    )
    planned = {step.name: step.planned for step in steps}

    assert planned["forwarding"] is running.Planned.NO_ORGANIZATION
    assert planned["tenant-sharing"] is running.Planned.ATTEMPT
    assert ".onmicrosoft.com" in running.BECAUSE[running.Planned.NO_ORGANIZATION]

    with_domain = running.plan(
        site_url=None,
        tenant_url=ADMIN,
        has_graph_token=True,
        tenant_id="contoso.onmicrosoft.com",
        certificate=True,
    )
    assert {s.name: s.planned for s in with_domain}["forwarding"] is (
        running.Planned.ATTEMPT
    )


@pytest.mark.skipif(not shutil.which("pwsh"), reason="PowerShell 7 is not installed")
def test_the_collector_names_the_organisation_by_its_domain_and_only_that():
    module = COLLECTORS / "powershell" / "exchange" / "modules" / "Organization.psm1"
    script = (
        f"Import-Module '{module}' -Force; "
        "Get-ExchangeOrganization -TenantId ' contoso.onmicrosoft.com '; "
        "foreach ($v in @('contoso.sharepoint.com', "
        f"'{DIRECTORY}', '', 'https://contoso.onmicrosoft.com')) {{ "
        "try { Get-ExchangeOrganization -TenantId $v; 'accepted' } "
        "catch { 'refused' } }"
    )
    answers = subprocess.run(
        ["pwsh", "-NoProfile", "-Command", script],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.split()

    assert answers == ["contoso.onmicrosoft.com"] + ["refused"] * 4


def test_the_collector_no_longer_passes_its_host_as_the_organisation():
    """The script reads the organisation from the function above, and the
    host it files evidence under never reaches `-Organization`."""
    script = (
        COLLECTORS / "powershell" / "exchange" / "Get-ExchangeEvidence.ps1"
    ).read_text(encoding="utf-8")

    assert "Get-ExchangeOrganization -TenantId $TenantId" in script
    assert "-Organization $TenantHost" not in script
    assert "if ($TenantHost) { $TenantHost }" not in script
