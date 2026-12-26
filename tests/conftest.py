"""Shared paths and helpers.

Nothing here reaches a network or a tenant. The whole suite runs offline
against fixtures, which is the only way the engine can be tested at all: a
test that needs a tenant is a test that does not run.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]

#: The product's content lives inside the package, so that an installed copy
#: carries it. The tests read the same files the package ships rather than a
#: second copy at the repository root: two copies would drift, and the one the
#: tests agreed with would be the one nobody installs.
DATA = ROOT / "src" / "m365_governance" / "data"
RULES = DATA / "rules"
FIXTURES = DATA / "fixtures" / "sharepoint"
ENTRA = DATA / "fixtures" / "entra"


def _is_evidence(path: Path) -> bool:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return False
    declared = document.get("$schema", "") if isinstance(document, dict) else ""
    return "/schemas/m365-governance/evidence/" in str(declared)


#: Every workload's fixtures. One list so that a schema guard covers a new
#: workload the day it is added, rather than the day somebody remembers to
#: widen a glob that named one directory.
#:
#: READ FROM WHAT EACH FILE DECLARES, NOT FROM A LIST OF FOLDERS. This named
#: two folders, and the Exchange and licensing fixtures were never held to the
#: evidence schema: the comment above described the defect it sat on.
EVIDENCE_FIXTURES = sorted(
    path for path in (DATA / "fixtures").glob("*/*.json") if _is_evidence(path)
)
SCHEMAS = DATA / "schemas"
PROFILES = DATA / "profiles"
COLLECTORS = DATA / "collectors"


def rule(rule_id: str) -> dict:
    for path in sorted(RULES.rglob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if data.get("id") == rule_id:
            return data
    raise AssertionError(f"rule {rule_id} not found under {RULES}")


def evidence(name: str) -> dict:
    """One fixture by name, from wherever the tree keeps it.

    IT USED TO NAME ITS FOLDERS. Two, then three when Entra arrived, and a
    fourth would have been added the day Exchange did -- by whoever noticed the
    FileNotFoundError, which is a worse way to find out than a search that just
    works. A fixture's workload decides which folder it lives in; nothing about
    that should be repeated here.
    """
    for path in sorted(FIXTURES.parent.rglob(f"{name}.json")):
        return json.loads(path.read_text(encoding="utf-8"))
    # FileNotFoundError and not an assertion: a caller that deliberately asks
    # for a fixture that may not exist catches it, and an assertion would turn
    # that into a failure about the wrong thing.
    raise FileNotFoundError(f"no fixture {name}.json under {FIXTURES.parent}")


def sabotage(document: dict, mutate) -> dict:
    """A deep copy with one thing broken. The original is never touched."""
    broken = copy.deepcopy(document)
    mutate(broken)
    return broken


@pytest.fixture
def list_rule() -> dict:
    return rule("SPO-LIST-001")


@pytest.fixture
def site_rule() -> dict:
    return rule("SPO-SITE-001")


# ── the suite cannot reach a tenant, and now it cannot pretend to ──────────
#
# THE DOCSTRING AT THE TOP OF THIS FILE SAID SO AND NOTHING ENFORCED IT.
#
# A test asserted that `collect` refuses a badly shaped `--output`. The guard it
# tested was removed when `--output` was given one meaning, so `main` ran the
# collector for real: PowerShell launched, `Connect-PnPOnline -Interactive`
# opened a browser, and the person running `pytest` was asked to sign in to
# whichever directory their browser was signed into. It named the client id
# from the test file, which is how it was found — after being met three times
# and blamed on the documentation.
#
# A promise in prose is not a property. This is the property: any test that
# tries to start the collector fails, naming itself, before a process exists.
#
# A test that needs the collector patches `_run` for itself, which is what the
# ones that mean to already do.
@pytest.fixture(autouse=True)
def _no_test_reads_this_machines_connections(monkeypatch, tmp_path_factory):
    """Give every test an empty connection store of its own.

    The store lives in the home of whoever runs the suite. A developer who has
    logged in has an active connection there, and every command a test invokes
    in this process would then consult it: the suite passed on a machine that
    had never logged in and failed on the first one that had. A test that
    needs a store sets `M365G_HOME` itself, after this.
    """
    monkeypatch.setenv("M365G_HOME", str(tmp_path_factory.mktemp("m365g-home")))


@pytest.fixture
def forwarding_never_ran(monkeypatch):
    """The proof registry with the forwarding records withdrawn.

    EVERY COLLECTOR HAS READ A DIRECTORY NOW, so no collector is left to stand
    for one that has not. The properties that were held against such a
    collector are held against this instead: take a collector's records away
    and it is `none` again, which is the same statement and the stronger
    proof, because it shows the state is derived and not remembered.
    """
    from m365_governance import live_proof

    kept = live_proof._registry()["records"]
    monkeypatch.setitem(
        live_proof._registry(),
        "records",
        [r for r in kept if r.get("collector") != "forwarding"],
    )


@pytest.fixture(autouse=True)
def _no_test_signs_in_for_a_graph_token(monkeypatch):
    """Refuse to start the real sign-in that mints a Microsoft Graph token.

    The collector guard below watches one process boundary; the token runner
    is another, and a delegated token opens a browser on the machine running
    the suite. A test proves this path by handing `acquire` its own runner.
    """
    from m365_governance import graph_token

    def refused(timeout, environment=None):
        raise AssertionError(
            "a test reached the real Graph sign-in. Pass `run=` to "
            "graph_token.acquire or acquire_delegated, or patch them."
        )

    monkeypatch.setattr(graph_token, "_subprocess", refused)


#: Names and addresses that never leave this machine.
LOOPBACK = frozenset({"localhost", "127.0.0.1", "::1"})


@pytest.fixture(autouse=True)
def _no_test_reaches_the_network(monkeypatch, request):
    """Refuse every name lookup and every connection off this machine.

    THE MODULE DOCSTRING SAID IT AND NOTHING HELD IT. The Graph reader moved to
    an opener of its own, and three tests that replaced
    `urllib.request.urlopen` then replaced nothing: each sent a GET to
    `graph.microsoft.com`, with a token of `t`, and failed on the answer
    instead of on the leak. A test has to replace the transport the code
    actually uses, and this makes a test that did not fail where it happened.

    Recorded as well as raised, because the code under test may catch the
    refusal: a reader that turns every failure into `Unavailable` would make a
    leaking test pass. Local sockets stay open, so IPC with this machine is not
    mistaken for a network.
    """
    import socket

    attempts: list[str] = []
    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex

    def refuse(what: str):
        attempts.append(what)
        raise AssertionError(
            f"{request.node.nodeid} tried to reach the network ({what}). The "
            "suite runs offline: replace the transport the code under test "
            "actually uses."
        )

    def lookup(host, *rest, **named):
        if host is None or str(host) in LOOPBACK:
            return real_lookup(host, *rest, **named)
        refuse(f"a lookup of {host}")

    def off_machine(sock, address) -> bool:
        if sock.family not in (socket.AF_INET, socket.AF_INET6):
            return False
        return str(address[0] if isinstance(address, tuple) else address) not in (
            LOOPBACK
        )

    def connect(sock, address):
        if off_machine(sock, address):
            refuse(f"a connection to {address}")
        return real_connect(sock, address)

    def connect_ex(sock, address):
        if off_machine(sock, address):
            refuse(f"a connection to {address}")
        return real_connect_ex(sock, address)

    real_lookup = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    yield
    assert not attempts, (
        f"{request.node.nodeid} tried to reach the network and the refusal was "
        f"caught: {attempts}"
    )


@pytest.fixture(autouse=True)
def _no_test_reaches_a_tenant(monkeypatch, request):
    """Refuse to start the shipped collector from inside the suite."""
    from m365_governance import collecting

    real = collecting.subprocess.Popen

    def guarded(argv, *rest, **named):
        # AT THE BOUNDARY WHERE A PROCESS IS BORN, and not on the function that
        # asks for one. The plumbing tests run `_run` against a harmless
        # command on purpose, and one of them replaces `Popen` itself to prove
        # that a missing `pwsh` arrives as an outcome. Guarding here lets both
        # keep working: a test that patches `Popen` after this fixture wins,
        # which is the right order.
        # THE ENTRY POINT, NOT THE DIRECTORY. `pwsh -File <collector>.ps1` is
        # the thing that connects; a test that imports a module inline to check
        # what a function emits reaches nothing, and refusing it would be this
        # guard forbidding the offline tests it exists to protect.
        parts = [str(part) for part in (argv or [])]
        entry = ""
        for flag in ("-File", "-file"):
            if flag in parts and parts.index(flag) + 1 < len(parts):
                entry = parts[parts.index(flag) + 1]
        if entry.endswith(".ps1") and (
            "data/collectors" in entry or "data\\collectors" in entry
        ):
            raise AssertionError(
                f"{request.node.nodeid} tried to start the shipped collector. "
                "No test may: the process authenticates, and on a machine with "
                "a browser it opens a sign-in against whatever directory is "
                "signed in. Patch `collecting._run` for this test, or assert on "
                "the refusal that should have happened before the process."
            )
        return real(argv, *rest, **named)

    monkeypatch.setattr(collecting.subprocess, "Popen", guarded)
