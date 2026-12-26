"""Two ways to authenticate, and the caller has to have chosen exactly one.

A delegated run sees what one person sees. An application with a certificate
sees what the tenant granted the application. They answer differently, an empty
result means something different in each, and the evidence has to say which
produced it -- so a command line that names both, or half of one, is refused
before anything reaches a tenant.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from m365_governance.cli import AmbiguousIdentity, _authentication, main


class _Args:
    def __init__(self, **fields):
        self.client_id = "c0ffee00-0000-4000-8000-000000000001"
        self.device_login = False
        self.tenant_id = None
        self.certificate_path = None
        self.certificate_password_env = None
        for name, value in fields.items():
            setattr(self, name, value)


def test_a_delegated_sign_in_needs_nothing_else():
    _authentication(_Args())
    _authentication(_Args(device_login=True))


def test_both_modes_at_once_is_refused(tmp_path):
    pfx = tmp_path / "app.pfx"
    pfx.write_bytes(b"not a real certificate")
    with pytest.raises(AmbiguousIdentity) as caught:
        _authentication(
            _Args(certificate_path=pfx, tenant_id="a-tenant", device_login=True)
        )
    assert "Choose one" in str(caught.value)


def test_a_certificate_without_a_directory_is_refused(tmp_path):
    pfx = tmp_path / "app.pfx"
    pfx.write_bytes(b"not a real certificate")
    with pytest.raises(AmbiguousIdentity) as caught:
        _authentication(_Args(certificate_path=pfx))
    assert "--tenant-id" in str(caught.value)


def test_a_directory_without_a_certificate_is_refused():
    with pytest.raises(AmbiguousIdentity):
        _authentication(_Args(tenant_id="a-tenant"))


def test_a_password_variable_that_is_not_set_is_refused(tmp_path, monkeypatch):
    """The NAME is passed, never the value, so an unset name is a silent
    fallback to no password rather than an error nobody sees."""
    pfx = tmp_path / "app.pfx"
    pfx.write_bytes(b"not a real certificate")
    monkeypatch.delenv("M365_TEST_PW", raising=False)
    with pytest.raises(AmbiguousIdentity) as caught:
        _authentication(
            _Args(
                certificate_path=pfx,
                tenant_id="a-tenant",
                certificate_password_env="M365_TEST_PW",
            )
        )
    assert "empty or unset" in str(caught.value)


def test_a_certificate_that_is_not_there_is_refused(tmp_path):
    with pytest.raises(AmbiguousIdentity) as caught:
        _authentication(
            _Args(certificate_path=tmp_path / "absent.pfx", tenant_id="a-tenant")
        )
    assert "does not exist" in str(caught.value)


def test_the_password_itself_is_not_a_command_line_option():
    """It would be in the shell history and in the process list of every user
    on the machine. The option takes the name of an environment variable."""
    from m365_governance.cli import _build_parser

    for command in ("collect", "connect"):
        options = {
            option
            for action in _build_parser()
            ._subparsers._group_actions[0]  # type: ignore[union-attr]
            .choices[command]
            ._actions
            for option in action.option_strings
        }
        assert "--certificate-password-env" in options
        assert "--certificate-password" not in options


def test_the_certificate_run_is_recorded_as_an_application(tmp_path):
    """The evidence says which identity produced it, and it was hard-coded."""
    import json

    from m365_governance.collecting import Outcome, build_manifest, run_slice

    outcome = run_slice(
        "owners",
        client_id="c0ffee00-0000-4000-8000-000000000001",
        output=tmp_path / "out.json",
        site_url="https://contoso.sharepoint.com/sites/one",
        certificate_path=tmp_path / "app.pfx",
        tenant_id="a-tenant",
        dry_run=True,
    )
    # A dry run returns the command it would have run, and runs nothing.
    assert "-CertificatePath" in outcome.stdout
    assert "-TenantId" in outcome.stdout

    # A dry run has no state to account for, so the manifest is built from a
    # real outcome shape rather than from the dry one.
    ran = Outcome("owners", 0, 0.1, [], "", "")
    manifest = build_manifest(
        ran,
        directory=tmp_path,
        client_id="c0ffee00-0000-4000-8000-000000000001",
        site_url="https://contoso.sharepoint.com/sites/one",
        tenant_url=None,
        device_login=False,
        certificate_path=tmp_path / "app.pfx",
    )
    assert manifest["identity"]["method"] == "certificate"
    assert manifest["identity"]["client_id"] == "c0ffee00-0000-4000-8000-000000000001"
    # Nothing about the credential itself.
    assert "app.pfx" not in json.dumps(manifest)


def test_no_secret_reaches_the_collector_as_an_argument(tmp_path, monkeypatch):
    """What crosses the process boundary is the NAME of a variable."""
    from m365_governance.collecting import run_slice

    monkeypatch.setenv("M365_TEST_PW", "hunter2")
    outcome = run_slice(
        "owners",
        client_id="c0ffee00-0000-4000-8000-000000000001",
        output=tmp_path / "out.json",
        site_url="https://contoso.sharepoint.com/sites/one",
        certificate_path=tmp_path / "app.pfx",
        tenant_id="a-tenant",
        certificate_password_env="M365_TEST_PW",
        dry_run=True,
    )
    assert "M365_TEST_PW" in outcome.stdout
    assert "hunter2" not in outcome.stdout


# ---------------------------------------------------------------------------
# A run that names the application's certificate signs nobody in
#
# The licensing collector takes no certificate file, so the certificate was
# left out of its arguments, and a collector given none signs a person in. A
# run that named the application's certificate would have opened a sign-in for
# somebody, read with that person's permissions, and filed the evidence as
# delegated.

TENANT = "https://contoso-admin.sharepoint.com"
DIRECTORY = "9a1f0c7e-0000-4000-8000-00000000dead"
CLIENT = "c0ffee00-0000-4000-8000-000000000001"


def _collect_licensing(tmp_path, *identity: str) -> int:
    return main(
        [
            "collect",
            "licensing",
            "--client-id",
            CLIENT,
            "--tenant-url",
            TENANT,
            *identity,
            "--output",
            str(tmp_path / "out"),
            "--dry-run",
        ]
    )


def test_collect_refuses_a_certificate_its_collector_cannot_sign_in_with(
    capsys, tmp_path, monkeypatch
):
    # Whether this machine has PowerShell is not the question here.
    monkeypatch.setattr("m365_governance.collecting.preflight", lambda: [])
    pfx = tmp_path / "app.pfx"
    pfx.write_bytes(b"not a real certificate")

    code = _collect_licensing(
        tmp_path, "--tenant-id", DIRECTORY, "--certificate-path", str(pfx)
    )

    err = capsys.readouterr().err
    assert code == 2
    assert "refusing to run" in err and "signs a person in" in err
    # It names the command that collects it as a person, which is what works.
    assert "m365g collect licensing" in err
    # The refusal is about the certificate, not the collection.
    assert _collect_licensing(tmp_path) == 0


def test_a_certificate_run_plans_no_sign_in_for_a_person():
    """The run attempts what its plan attempts, so the plan is where it stops:
    every collector that can sign in as the application is planned as before,
    and each that cannot is listed as not run, with the reason."""
    from m365_governance import collecting, running

    def planned(**identity):
        steps = running.plan(
            site_url=None, tenant_url=TENANT, has_graph_token=True, **identity
        )
        return {step.name: step.planned for step in steps}

    application = planned(tenant_id="contoso.onmicrosoft.com", certificate=True)
    person = planned()

    cannot = {n for n, s in collecting.SLICES.items() if not s.takes_certificate}
    assert "licensing" in cannot
    assert {n for n in application if application[n] != person[n]} == cannot
    for name in cannot:
        assert application[name] is running.Planned.NO_APPLICATION_SIGN_IN
        assert person[name] is running.Planned.ATTEMPT
    assert "sign a person in" in running.BECAUSE[running.Planned.NO_APPLICATION_SIGN_IN]


def test_no_caller_hands_a_collector_a_certificate_it_would_drop(tmp_path, monkeypatch):
    """Held where the process starts as well as where the commands refuse."""
    from m365_governance import collecting

    started = []
    monkeypatch.setattr(collecting, "_run", lambda *args: started.append(args))

    for dry_run in (True, False):
        with pytest.raises(ValueError) as refusal:
            collecting.run_slice(
                "licensing",
                client_id=CLIENT,
                output=tmp_path,
                tenant_url=TENANT,
                tenant_id=DIRECTORY,
                certificate_path=tmp_path / "app.pfx",
                dry_run=dry_run,
            )
        assert "signs a person in" in str(refusal.value)
    assert started == []


# ---------------------------------------------------------------------------
# A dry run says who would sign in, on any machine
#
# The Graph dry run named its identity, and the PowerShell one printed only the
# command, whose arguments decide it for somebody who knows which of them do.
# It was also refused on a machine without PowerShell, although it starts no
# process, so somebody finding out whether a machine was ready was told only
# that it was not.


def _dry_run_sites(tmp_path, *identity: str) -> int:
    return main(
        [
            "collect",
            "sites",
            "--client-id",
            CLIENT,
            "--tenant-url",
            TENANT,
            *identity,
            "--output",
            str(tmp_path / "out"),
            "--dry-run",
        ]
    )


def test_a_powershell_dry_run_names_who_would_sign_in(capsys, tmp_path, monkeypatch):
    monkeypatch.setattr("m365_governance.collecting.preflight", lambda: [])
    pfx = tmp_path / "app.pfx"
    pfx.write_bytes(b"not a real certificate")

    for identity, said in (
        ((), f"a delegated sign-in, as whoever signs in through application {CLIENT}"),
        (
            ("--device-login",),
            "a delegated sign-in by device code, as whoever signs in through "
            f"application {CLIENT}",
        ),
        (
            ("--tenant-id", DIRECTORY, "--certificate-path", str(pfx)),
            f"an application-only sign-in from {pfx} for application {CLIENT} "
            f"in directory {DIRECTORY}",
        ),
    ):
        code = _dry_run_sites(tmp_path, *identity)
        out = capsys.readouterr().out
        assert code == 0, identity
        assert "-Mode TenantSites" in out
        assert f"using {said}." in out


def _delegated_sign_ins(collector: Path) -> list[str]:
    """Every sign-in statement under a collector that signs a person in.

    Comments go first, and a statement continued with a backtick is read whole.
    One that names a certificate or a thumbprint, or passes its parameters
    splatted, signs in as the application and is left out.
    """
    statements = []
    for path in sorted(collector.rglob("*.ps*1")):
        text = re.sub(r"<#.*?#>", "", path.read_text(encoding="utf-8"), flags=re.S)
        text = re.sub(r"`\r?\n\s*", " ", text)
        for line in text.splitlines():
            code = line.split("#", 1)[0]
            if not re.match(r"\s*Connect-(PnPOnline|ExchangeOnline|MgGraph)\b", code):
                continue
            if "Certificate" in code or "@" in code:
                continue
            statements.append(code.strip())
    return statements


def test_each_collector_says_which_application_a_person_signs_in_through():
    """Read from the collectors, so the declaration cannot drift from them."""
    from m365_governance import collecting

    for name, chosen in collecting.SLICES.items():
        if chosen.source != "powershell":
            continue
        statements = _delegated_sign_ins(chosen.collector.parent)
        assert statements, name
        handed = all(re.search(r"-(ClientId|AppId)\b", s) for s in statements)
        assert bool(chosen.delegated_through) is not handed, (name, statements)


@pytest.mark.parametrize("name", ["forwarding", "licensing"])
def test_a_dry_run_names_the_application_a_person_signs_in_through(
    capsys, tmp_path, monkeypatch, name
):
    """`--client-id` reaches these collectors and decides nothing there."""
    from m365_governance import collecting

    monkeypatch.setattr(collecting, "preflight", lambda: [])

    code = main(
        [
            "collect",
            name,
            "--client-id",
            CLIENT,
            "--tenant-url",
            TENANT,
            "--output",
            str(tmp_path / "out"),
            "--dry-run",
        ]
    )

    said = capsys.readouterr().out.strip().splitlines()[-1]
    assert code == 0
    assert collecting.SLICES[name].delegated_through in said
    assert f"through application {CLIENT}" not in said
    assert f"--client-id {CLIENT} is not used" in said


def _scopes_asked_for(script: Path) -> tuple[list[str], list[str]]:
    """The scopes a script asks a person for: always, and only when opted in.

    Read from the script rather than restated, so a permission added there and
    not declared here, or declared here and not asked for, fails.
    """
    text = script.read_text(encoding="utf-8")
    code = "\n".join(line.split("#", 1)[0] for line in text.splitlines())
    always = re.search(r"\$scopes = @\(([^)]*)\)", code)
    added = re.findall(r"\$scopes \+= '([^']+)'", code)
    assert always, script
    return re.findall(r"'([^']+)'", always.group(1)), added


def test_licensing_declares_the_permissions_it_asks_a_person_for():
    """`Organization.Read.All` was asked for on every run, for a read none made.

    Microsoft documents `LicenseAssignment.Read.All` as the least privileged
    permission for subscribedSkus; `Organization.Read.All` is the least only for
    `/directory/subscriptions`, which the collector reads with
    `-IncludeSubscriptions` alone.
    """
    from m365_governance import collecting

    chosen = collecting.SLICES["licensing"]
    always, added = _scopes_asked_for(chosen.collector)

    assert always == list(chosen.permissions)
    assert "Organization.Read.All" not in always
    assert added == ["Organization.Read.All"]
    # Added under the opt-in switch, and under nothing else.
    text = chosen.collector.read_text(encoding="utf-8")
    assert re.search(
        r"if \(\$Subscriptions\) \{\s*\$scopes \+= 'Organization\.Read\.All'", text
    )


def test_the_engine_does_not_opt_licensing_into_the_subscriptions():
    """So the declared permissions are the whole of what a person is asked."""
    from m365_governance import collecting

    argv = collecting.run_slice(
        "licensing",
        client_id=CLIENT,
        output=Path("/nowhere"),
        tenant_url="contoso.onmicrosoft.com",
        period="D30",
        dry_run=True,
    ).stdout.split()

    assert "-IncludeSubscriptions" not in argv


def test_a_dry_run_without_powershell_still_says_what_it_would_run(
    capsys, tmp_path, monkeypatch
):
    absent = "PowerShell 7 is not installed."
    monkeypatch.setattr("m365_governance.collecting.preflight", lambda: [absent])

    code = _dry_run_sites(tmp_path)

    captured = capsys.readouterr()
    # Exit 2, as the run would: a dry run never promises what the machine
    # cannot do.
    assert code == 2
    assert "-Mode TenantSites" in captured.out
    assert "using a delegated sign-in" in captured.out
    assert f"not run here: {absent}" in captured.err


def test_without_powershell_the_run_itself_is_refused_before_a_process(
    capsys, tmp_path, monkeypatch
):
    from m365_governance import collecting

    absent = "PowerShell 7 is not installed."
    monkeypatch.setattr(collecting, "preflight", lambda: [absent])
    started = []
    monkeypatch.setattr(collecting, "_run", lambda *args: started.append(args))

    code = main(
        [
            "collect",
            "sites",
            "--client-id",
            CLIENT,
            "--tenant-url",
            TENANT,
            "--output",
            str(tmp_path / "out"),
        ]
    )

    assert code == 2
    assert absent in capsys.readouterr().err
    assert started == []


# ---------------------------------------------------------------------------
# An identifier that cannot be an application registration


MALFORMED = [
    "not-a-guid",
    "",
    "   ",
    "1111",
    "11111111-2222-3333-4444-5555555555",
    "an-app",
]


@pytest.mark.parametrize("value", MALFORMED, ids=lambda v: repr(v))
def test_an_identifier_that_cannot_be_a_registration_is_refused_before_the_network(
    capsys, value
):
    """Exit 2, and no process is started.

    Audited on 2026-08-20 against a live tenant: a value of the wrong shape
    started PowerShell, opened a browser, and failed in the directory with
    `AADSTS700016`. The product's own worst error was diagnosed by Microsoft,
    in a window, outside the terminal a person was looking at.
    """
    code = main(
        [
            "connect",
            "--client-id",
            value,
            "--tenant-url",
            "https://contoso-admin.sharepoint.com",
        ]
    )

    assert code == 2
    err = capsys.readouterr().err
    assert "not an application registration" in err
    assert "Traceback" not in err


def test_a_well_formed_identifier_is_not_a_claim_that_it_exists():
    """The shape check removes a class of failure. It proves nothing else."""
    from m365_governance.cli import _application_id

    _application_id("c0ffee00-0000-4000-8000-000000000001")


def test_a_documentation_placeholder_never_reaches_a_directory():
    """FOUND BY THE OWNER MEETING IT TWICE IN ONE EVENING.

    The manual prints a specimen of what `connect` reports, and a specimen
    contains a client id. Somebody copied it, ran it against their own tenant,
    and met `AADSTS700016: Application with identifier
    '11111111-2222-3333-4444-555555555555' was not found in the directory ...`
    — an error naming their directory, which reads as though something is wrong
    with it.

    The GUID is well formed, so shape validation passes it. This is the same
    principle one step further: a failure the directory should never have been
    asked about is refused before a browser opens.
    """
    import pytest

    from m365_governance.cli import AmbiguousIdentity, _application_id

    for placeholder in (
        "11111111-2222-3333-4444-555555555555",
        "AAAAAAAA-BBBB-4CCC-8DDD-EEEEEEEEEEEE",
        "00000000-0000-0000-0000-000000000000",
    ):
        with pytest.raises(AmbiguousIdentity) as refusal:
            _application_id(placeholder)
        assert "documentation placeholder" in str(refusal.value)


def test_a_rehearsal_may_use_the_identifier_the_manual_prints():
    """`--dry-run` contacts nothing, and a guard that refused the documented
    example in the one mode where it is safe would make the manual unusable."""
    from m365_governance.cli import _application_id

    _application_id("11111111-2222-3333-4444-555555555555", reaches_a_directory=False)
