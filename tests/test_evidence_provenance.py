"""What a PowerShell document says about the session that read it.

THE GRANT WAS A CONSTANT. `New-Evidence` wrote `scopes: ["AllSites.Read"]`
into every document from every PowerShell collector, and `source_system`
defaulted to SharePoint Online. Run offline with its module absent, the
Exchange collector wrote a document about Exchange Online that described
itself as a SharePoint read under a SharePoint grant, with the client id it had
been given although it had signed in as nothing.

A document now records the grants its session reports. A grant nobody read is
`not-established`, the contract's word for unknown, and never `[]`, which
docs/EVIDENCE-SCHEMA.md reads as "no permissions were needed"; `[]` is kept
for a session that reported holding none. The client id is the application
the session reports, and is null when nothing signed in as one.

Nothing here reaches a tenant. The modules are imported on their own, and the
one command a session would answer is replaced by a function returning a token
built here.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest

from conftest import COLLECTORS

POWERSHELL = COLLECTORS / "powershell"
EVIDENCE = POWERSHELL / "sharepoint" / "modules" / "Evidence.psm1"
CONNECTION = POWERSHELL / "sharepoint" / "modules" / "Connection.psm1"

needs_pwsh = pytest.mark.skipif(
    not shutil.which("pwsh"), reason="PowerShell 7 is not installed"
)


def _pwsh(script: str):
    done = subprocess.run(
        ["pwsh", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _provenance(*steps: str) -> dict:
    """The provenance of one envelope, after the given steps."""
    return _pwsh(
        f"Import-Module '{EVIDENCE}' -Force; "
        + " ".join(steps)
        + " (New-Evidence -Resource @{} -Facts @{} -Requested @() -Completed @())"
        ".provenance | ConvertTo-Json -Depth 6 -Compress"
    )


START = (
    "Initialize-Evidence -CollectorName 'c' -CollectorVersion '0' "
    "-TenantHost 'contoso.sharepoint.com'"
)


@needs_pwsh
def test_a_document_claims_no_grant_that_nobody_read():
    provenance = _provenance(f"{START};")

    assert provenance["scopes"] == ["not-established"]
    assert provenance["client_id"] is None, (
        "an unbound [string] is '', and '' is a client id that names nothing"
    )
    assert _provenance(f"{START} -Scopes $null;")["scopes"] == ["not-established"]


@needs_pwsh
def test_a_session_that_reported_no_grant_is_recorded_as_holding_none():
    assert _provenance(f"{START} -Scopes @();")["scopes"] == []


@needs_pwsh
def test_a_document_records_the_grants_it_was_given_once_each():
    provenance = _provenance(
        f"{START} -Scopes 'Sites.Read.All', '', 'AllSites.Read', 'Sites.Read.All';"
    )

    assert provenance["scopes"] == ["AllSites.Read", "Sites.Read.All"]


@needs_pwsh
def test_the_session_completes_the_provenance_once_it_has_connected():
    connected = _provenance(
        f"{START} -ClientId 'given';",
        "Set-EvidenceSession -Scopes 'User.Read.All', 'Organization.Read.All' "
        "-ClientId 'the-session-app';",
    )
    assert connected["scopes"] == ["Organization.Read.All", "User.Read.All"]
    assert connected["client_id"] == "the-session-app"

    # A session that names no application has not said there is none, and one
    # that reports its scopes as null has not said it holds none.
    silent = _provenance(
        f"{START} -ClientId 'given';", "Set-EvidenceSession -Scopes $null;"
    )
    assert silent["scopes"] == ["not-established"]
    assert silent["client_id"] == "given"

    # Only what is passed changes.
    kept = _provenance(
        f"{START} -Scopes 'Sites.Read.All';", "Set-EvidenceSession -ClientId 'app';"
    )
    assert kept["scopes"] == ["Sites.Read.All"]
    assert kept["client_id"] == "app"


@needs_pwsh
def test_completing_a_provenance_that_was_never_started_is_refused():
    done = subprocess.run(
        [
            "pwsh",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            f"Import-Module '{EVIDENCE}' -Force; "
            "try { Set-EvidenceSession -Scopes 'x'; 'accepted' } "
            "catch { $_.Exception.Message }",
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    assert "Initialize-Evidence was not called" in done.stdout


def _grant(claims: str) -> dict:
    """What `Get-SessionGrant` reads from a token holding these claims.

    `Get-PnPAccessToken -Decoded` returns a JWT whose `Claims` carry `Type` and
    `Value`, one claim per role. The stand-in is defined before the module is
    imported, so the module's call resolves to it and to nothing else.
    """
    return _pwsh(
        "function global:Get-PnPAccessToken { [CmdletBinding()] "
        "param($ResourceTypeName, [switch] $Decoded) "
        f"{claims} }}; "
        f"Import-Module '{CONNECTION}' -Force; "
        "Get-SessionGrant | ConvertTo-Json -Depth 4 -Compress"
    )


def _claim(kind: str, value: str) -> str:
    return f"[pscustomobject]@{{ Type = '{kind}'; Value = '{value}' }}"


@needs_pwsh
def test_the_grant_is_read_from_a_delegated_token():
    token = ", ".join(
        [_claim("scp", "MyFiles.Read AllSites.Read"), _claim("tid", "the-tid")]
    )
    grant = _grant(f"[pscustomobject]@{{ Claims = @({token}) }}")

    assert grant == {
        "scopes": ["AllSites.Read", "MyFiles.Read"],
        "observed_tenant_id": "the-tid",
    }


@needs_pwsh
def test_the_grant_is_read_from_an_application_token():
    token = ", ".join(
        [_claim("roles", "Sites.FullControl.All"), _claim("roles", "User.Read.All")]
    )
    grant = _grant(f"[pscustomobject]@{{ Claims = @({token}) }}")

    assert grant == {
        "scopes": ["Sites.FullControl.All", "User.Read.All"],
        "observed_tenant_id": None,
    }


@needs_pwsh
def test_a_token_that_cannot_be_read_establishes_nothing_and_fails_nothing():
    grant = _grant("throw 'no connection'")

    assert grant == {"scopes": None, "observed_tenant_id": None}


@needs_pwsh
def test_a_token_naming_no_grant_is_read_as_holding_none():
    grant = _grant(f"[pscustomobject]@{{ Claims = @({_claim('tid', 'the-tid')}) }}")

    assert grant == {"scopes": [], "observed_tenant_id": "the-tid"}


@needs_pwsh
def test_the_connect_check_still_lists_what_it_read_or_nothing():
    """`login` and `connect` print an empty list as `none reported by the
    connection`, their own word, so the failure stays an empty list there."""
    facts = _pwsh(
        "function global:Get-PnPAccessToken { [CmdletBinding()] "
        "param($ResourceTypeName, [switch] $Decoded) throw 'no connection' }; "
        "function global:Get-PnPConnection { [pscustomobject]@{ "
        "Url = 'https://contoso.sharepoint.com'; ClientId = 'app'; "
        "ConnectionType = 'O365' } }; "
        f"Import-Module '{CONNECTION}' -Force; "
        "Get-ConnectionFacts -TenantHost 'contoso.sharepoint.com' "
        "| ConvertTo-Json -Depth 4 -Compress"
    )

    assert facts["scopes"] == []
    assert facts["observed_tenant_id"] is None


def _script(*parts: str) -> str:
    return POWERSHELL.joinpath(*parts).read_text(encoding="utf-8")


def test_no_collector_writes_a_grant_it_did_not_read():
    """A document's `scopes` key is never a literal list. A `$scopes`
    variable is what a collector asks a sign-in for, which is a request and
    is allowed; the key is what a document says the session held."""
    for path in sorted(POWERSHELL.rglob("*.ps*1")):
        text = path.read_text(encoding="utf-8")
        for line in text.splitlines():
            if line.lstrip().startswith("#"):
                continue
            literal = re.search(r"(?<![\$\w])scopes\s*=\s*@\(\s*'", line)
            assert not literal, (path.name, line)


def test_every_exchange_document_names_exchange_online():
    script = _script("exchange", "Get-ExchangeEvidence.ps1")
    calls = script.count("(New-Evidence")

    assert calls == 2
    assert script.count("-SourceSystem 'Exchange Online'") == calls


@pytest.mark.parametrize(
    ("parts", "certificate"),
    [
        (("exchange", "Get-ExchangeEvidence.ps1"), "$CertificatePath"),
        (("licensing", "Get-LicensingEvidence.ps1"), "$CertificateThumbprint"),
    ],
)
def test_a_collector_records_an_application_only_when_it_signs_in_as_one(
    parts, certificate
):
    """Both sign in as the given application only with a certificate. Without
    one they use their module's own registration, and the given id was
    recorded anyway."""
    script = _script(*parts)
    start = script.split("\nInitialize-Evidence", 1)[1].split("\n\n", 1)[0]

    assert f"-ClientId $(if ({certificate}) {{ $ClientId }} else {{ $null }})" in start


def test_sharepoint_and_licensing_record_what_their_session_reports():
    spo = _script("sharepoint", "Get-SpoEvidence.ps1")
    assert "-Scopes (Get-SessionGrant).scopes" in spo
    assert spo.index("Connect-Collector -Mode") < spo.index("Get-SessionGrant")

    licensing = _script("licensing", "Get-LicensingEvidence.ps1")
    connected = licensing.index("Connect-Directory -Tenant")
    recorded = licensing.index("Set-EvidenceSession")
    assert connected < recorded < licensing.index("# --- what is assigned")
