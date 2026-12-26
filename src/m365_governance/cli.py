"""Command line.

Nothing here writes to a tenant's content or settings: remediation is text in a
rule, addressed to a person. The one write is the application registration
`setup` makes when an administrator agrees (`D90`, `setting_up.register`).

The commands split into three kinds, and the split is worth keeping:

  read the repository   list-rules, show-rule, doctor
  read the evidence     stats
  produce a result      validate, evaluate, assess, report, diff
  check one that came    verify

Only the third kind reaches a conclusion, and only `evaluate` and `assess`
reach a new one. `report` and `diff` re-read conclusions somebody already
stored, which is why they never need rules: a stored report carries what it
was decided from.

`assess` is `evaluate` plus everything needed to hand the result to somebody
else: the evidence it was decided from, the versions that decided it, and
digests over all of it. `verify` is the other side of that, and it is
deliberately a separate command, because checking something that arrived must
not require the thing that made it.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

from . import (
    COMMAND,
    __version__,
    access,
    applications,
    assessment,
    bundling,
    canonical,
    capabilities,
    collecting,
    comparison,
    composing,
    conditional_access,
    connecting,
    excepting,
    explaining,
    graph,
    graph_slice,
    graph_token,
    grouping,
    groups,
    guests,
    identity,
    live_proof,
    migration,
    migration_graph,
    presentation,
    presenting,
    reference,
    reporting,
    running,
    scenarios,
    service_principals,
    sessions,
    setting_up,
    tenant_governance,
)
from . import doctor as doctor_module
from . import inspect as inspect_module
from . import project as project_file
from .engine import evaluate
from .loader import DocumentError, load_evidence, load_profile, load_rules
from .reporting import (
    many_to_html,
    many_to_json,
    many_to_markdown,
    to_html,
    to_json,
    to_markdown,
)
from .resources import Source, packaged, resolve
from .results import DuplicateResource, Outcome, Run, RunSet
from .validator import validate_evidence_document, validate_rules

#: `None` means "use what shipped with this version". A path means "use
#: exactly this, and nothing else". There is no third option: the packaged set
#: and a supplied set are never merged, because a rule set assembled from both
#: exists only in the memory of whoever typed the command.
#:
#: These were `Path("rules")` and `Path("profiles/default.yaml")`, resolved
#: against the working directory, which is why an installed copy could not
#: find its own rules.
RULES_HELP = (
    "a directory of rule files. Omit to use the rules that shipped with this "
    "version; supplying one replaces them entirely rather than adding to them"
)
PROFILE_HELP = (
    "a profile file. Omit to use the packaged default, which selects every rule"
)


#: Where the manual is. Printed by every `--help`, because a documentation set
#: nobody can reach from the tool is a documentation set for people who already
#: knew where it was: not one line of help named it, and the manual explaining
#: every command below lives on a different site, in a different repository.
DOCS = "Documentation: https://ph7x.com/tools/m365-governance-as-code/docs/"


#: Every alias the entry points install, so help printed under an alias says the
#: name that was actually invoked. A person following `--help` output should be
#: able to paste it back into the same shell, and a hardcoded `prog` breaks that
#: for exactly the readers the alias exists for.
ALIASES = frozenset({COMMAND, "m365-governance"})


def _invoked_as() -> str:
    """The name this process was started with, when it is one we install.

    `sys.argv[0]` is whatever the shell resolved: an absolute path, a wrapper,
    `__main__.py` under `python -m`, or a PyInstaller binary. Only a name this
    project actually installs is trusted; anything else falls back to the
    documented command rather than printing a path into a usage line.
    """
    name = os.path.basename(sys.argv[0] or "")
    return name if name in ALIASES else COMMAND


def _overview(command: str) -> str:
    """What `--help` says first: where to start, then the commands by group."""
    width = max(len(group.name) for group in grouping.GROUPS)
    groups = "\n".join(
        f"  {group.name.ljust(width)}  {group.says}" for group in grouping.GROUPS
    )
    return f"""Microsoft 365 governance checks that show their work.

Start here
  {command} engine setup                       this machine, and the app registration
  {command} login --client-id ID --tenant-url https://TENANT-admin.sharepoint.com
  {command} status                             which connection is active
  {command} spo site list                      read, and see it in the terminal
  {command} spo site list --evidence-out DIR   read, and keep the evidence
  {command} governance run --site-url URL      from a target to a report

Session
  login       sign in and keep the session for later commands
  status      the active connection, from the local record. Reaches no tenant
  logout      remove a stored session and its record
  connection  the stored connections: list, use NAME, remove NAME
  connect     ask the tenant: does this identity sign in, and what may it read

Commands, by group ({command} GROUP lists what a group holds)
{groups}

Reading and collecting are one act with two outcomes: what is printed is a
view, and the evidence (the documents with their provenance, which is what
rules evaluate) is kept only where --evidence-out says.

--output text|json|csv|md chooses how a result is shown. --help works on every
command. The earlier flat names (collect, list-rules, run, ...) still work."""


def _documented(sub, prog: str | None = None):
    """Make every parser this subparsers action creates name the manual.

    With `prog`, each is also named `PROG NAME`. Without it argparse derives
    the name from the parent's, which is right once the parent's is.
    """
    add_parser = sub.add_parser

    def _with_docs(name, **kwargs):
        kwargs.setdefault("epilog", DOCS)
        kwargs.setdefault("formatter_class", argparse.RawDescriptionHelpFormatter)
        if prog is not None:
            kwargs.setdefault("prog", f"{prog} {name}")
        return add_parser(name, **kwargs)

    sub.add_parser = _with_docs
    return sub


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=_invoked_as(),
        usage="%(prog)s [--version] COMMAND ...",
        description=_overview(_invoked_as()),
        epilog=DOCS,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=__version__)
    # The overview above is the listing: by group, in the order somebody meets
    # the commands. The parser's own flat listing would repeat every name
    # after it, so it is not printed; `--help` on any command still is.
    sub = parser.add_subparsers(
        dest="command", required=True, metavar="COMMAND", help=argparse.SUPPRESS
    )

    # Wrapped so that every parser created below carries the manual without
    # each of sixteen call sites remembering to. One that forgot would be the
    # command whose reader most needed it. The nested ones are wrapped too:
    # `collector list` and `connection use` printed no manual while only these
    # were. The name is given as well, because a prog derived from the custom
    # usage above read `m365g [--version] COMMAND ... list-rules`.
    _documented(sub, prog=_invoked_as())

    listing = sub.add_parser(
        "list-rules", help="every rule, with the kind of claim it makes"
    )
    listing.add_argument("--rules", type=Path, default=None, help=RULES_HELP)

    showing = sub.add_parser(
        "show-rule", help="one rule in full, including what it does not establish"
    )
    showing.add_argument("rule_id", metavar="ID")
    showing.add_argument("--rules", type=Path, default=None, help=RULES_HELP)

    collect = sub.add_parser(
        "collect",
        help="run a collector against a tenant and write evidence. Evaluates nothing",
    )
    collect.add_argument(
        "slice",
        metavar="SLICE",
        choices=sorted(collecting.SLICES),
        help="; ".join(f"{s.name}: {s.describes}" for s in collecting.SLICES.values()),
    )
    collect.add_argument(
        "--client-id",
        help="an Entra ID app registration. Required: PnP.PowerShell has "
        "shipped no application of its own since 2.12.0",
    )
    collect.add_argument(
        "--output",
        type=Path,
        metavar="FORMAT|DIRECTORY",
        help="how to show what was read: text (the default), json, csv or md. "
        "A directory here is the earlier spelling of --evidence-out and still "
        "works, with the earlier report",
    )
    collect.add_argument(
        "--where",
        action="append",
        metavar="COLUMN=VALUE",
        help="show only the resources whose column prints this value, such as "
        "sharing.capability=Disabled or hub.requires_join_approval=true. "
        "Repeat it to require several. A refusal is found by its state in "
        "brackets: site_guests.guests=[permission-denied]. It chooses what is "
        "shown, never what is read or kept",
    )
    collect.add_argument(
        "--sort",
        metavar="COLUMN",
        help="order the view by this column: numbers first, then text",
    )
    collect.add_argument(
        "--evidence-out",
        type=Path,
        metavar="DIRECTORY",
        help="keep the evidence here: the documents with their provenance, "
        "which is what rules evaluate. Without it what is shown is a view and "
        "the evidence is not kept",
    )
    collect.add_argument(
        "--project",
        type=Path,
        help=(
            f"a project file. Omit to use the nearest {project_file.NAME} "
            f"from here upwards, if there is one"
        ),
    )
    collect.add_argument(
        "--connection",
        metavar="NAME",
        help="use this stored connection, from `login`. Omit to use the active "
        "one, if it is for the tenant this command is aimed at",
    )
    collect.add_argument("--site-url")
    collect.add_argument("--tenant-url", help="https://<tenant>-admin.sharepoint.com")
    collect.add_argument(
        "--device-login",
        action="store_true",
        help="authenticate with a device code, for hosts with no browser",
    )
    collect.add_argument(
        "--tenant-id",
        help=(
            "the directory, as an id or a domain; forwarding takes only the "
            "primary .onmicrosoft.com domain. Required with a certificate"
        ),
    )
    collect.add_argument(
        "--certificate-path",
        type=Path,
        help=(
            "a PFX holding the application's certificate and private key. "
            "App-only: the run authenticates as the application, not as you"
        ),
    )
    collect.add_argument(
        "--certificate-password-env",
        metavar="NAME",
        help=(
            "the NAME of an environment variable holding the PFX password, "
            "never the password itself: an argument is in the shell history "
            "and in the process list of every user on the machine"
        ),
    )
    collect.add_argument(
        "--count-unique-scopes",
        action="store_true",
        help="permissions only: walk every item of every list",
    )
    collect.add_argument(
        "--period",
        choices=("D7", "D30", "D90", "D180"),
        default=None,
        # NO DEFAULT, AND THAT IS THE POINT. The four values are Microsoft's,
        # and a period this engine picked would put a window into the evidence
        # that nobody asked for: a report over thirty days answers a different
        # question from one over seven, and the difference does not show in the
        # number. A slice that takes a period and is given none records that
        # the usage report was not read.
        help=(
            "licensing only: the reporting window a usage read asks Microsoft "
            "for. Without it, no usage report is read"
        ),
    )
    collect.add_argument(
        "--dry-run",
        action="store_true",
        help="print what would run and who would sign in, and reach no tenant",
    )

    caps = sub.add_parser(
        "capabilities",
        help="what this engine collects, decides and promises. Reaches no tenant",
    )
    caps.add_argument("--rules", type=Path, default=None, help=RULES_HELP)
    caps.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="json is a published contract: capability-manifest, or "
        "capability-questions with --questions",
    )
    caps.add_argument(
        "--domains",
        action="store_true",
        help=(
            "the coverage matrix: every Microsoft 365 surface this engine "
            "claims, including the ones it cannot observe at all"
        ),
    )
    caps.add_argument(
        "--questions",
        action="store_true",
        help=(
            "what can be answered about a real tenant, rather than what is "
            "collected: one line per rule, with what decides it and why"
        ),
    )

    connect = sub.add_parser(
        "connect",
        help="reach a tenant and say what was established. Collects nothing",
    )
    connect.add_argument(
        "--client-id",
        help="an Entra ID app registration. Required: PnP.PowerShell has "
        "shipped no application of its own since 2.12.0",
    )
    connect.add_argument(
        "--connection",
        metavar="NAME",
        help="use this stored connection, from `login`. Omit to use the active "
        "one, if it is for the tenant this command is aimed at",
    )
    connect.add_argument("--site-url")
    connect.add_argument(
        "--project",
        type=Path,
        help=(
            f"a project file. Omit to use the nearest {project_file.NAME} "
            f"from here upwards, if there is one"
        ),
    )
    connect.add_argument("--tenant-url", help="https://<tenant>-admin.sharepoint.com")
    connect.add_argument(
        "--dry-run",
        action="store_true",
        help="print the command and reach no tenant. `collect` has had this "
        "since it existed; the command more likely to be run while finding "
        "out how any of this works had no way to be tried",
    )
    connect.add_argument(
        "--device-login",
        action="store_true",
        help="authenticate with a device code, for hosts with no browser",
    )
    connect.add_argument(
        "--tenant-id",
        help="the directory, as an id or a domain. Required with a certificate",
    )
    connect.add_argument(
        "--certificate-path",
        type=Path,
        help=(
            "a PFX holding the application's certificate and private key. "
            "App-only: the run authenticates as the application, not as you"
        ),
    )
    connect.add_argument(
        "--certificate-password-env",
        metavar="NAME",
        help=(
            "the NAME of an environment variable holding the PFX password, "
            "never the password itself: an argument is in the shell history "
            "and in the process list of every user on the machine"
        ),
    )
    connect.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="json for a consumer: the published `connection` contract",
    )

    setup = sub.add_parser(
        "setup",
        help="set this machine up and write a project file; registers the "
        "application only when an administrator agrees",
    )
    setup.add_argument("--client-id", help="an Entra ID application registration")
    setup.add_argument("--site-url")
    setup.add_argument("--tenant-url", help="https://<tenant>-admin.sharepoint.com")
    setup.add_argument("--tenant-id")
    setup.add_argument("--certificate-path", type=Path)
    setup.add_argument("--certificate-password-env", metavar="NAME")
    setup.add_argument(
        "--out",
        type=Path,
        default=Path(project_file.NAME),
        help=f"where to write. Default {project_file.NAME} here",
    )
    setup.add_argument(
        "--force",
        action="store_true",
        help="overwrite an existing project file",
    )
    setup.add_argument(
        "--install",
        action="store_true",
        help="install or update PowerShell 7 and PnP.PowerShell without asking",
    )
    setup.add_argument(
        "--register",
        action="store_true",
        help="register the application without asking: needs an administrator, "
        "who signs in and consents in a browser. The only write this engine makes",
    )
    setup.add_argument(
        "--application-name",
        default=setting_up.APPLICATION_NAME,
        help=f'what to call the registration. Default "{setting_up.APPLICATION_NAME}"',
    )
    setup.add_argument(
        "--device-login",
        action="store_true",
        help="register with a device code, for hosts with no browser",
    )

    run_cmd = sub.add_parser(
        "run",
        help="a configured target to a report, in one command",
    )
    run_cmd.add_argument(
        "--project",
        type=Path,
        help=f"a project file. Omit to use the nearest {project_file.NAME} "
        f"from here upwards, if there is one",
    )
    run_cmd.add_argument(
        "--connection",
        metavar="NAME",
        help="use this stored connection, from `login`. Omit to use the active "
        "one, if it is for the tenant this command is aimed at",
    )
    run_cmd.add_argument("--client-id")
    run_cmd.add_argument("--site-url")
    run_cmd.add_argument("--tenant-url", help="https://<tenant>-admin.sharepoint.com")
    run_cmd.add_argument(
        "--evidence-out",
        "--output",
        dest="output",
        type=Path,
        default=Path("./evidence"),
        metavar="DIRECTORY",
        help="where the evidence is written. Kept: it is what the conclusions "
        "were decided from, and a report without it cannot be checked. "
        "--output followed by a format word chooses the report format instead",
    )
    run_cmd.add_argument(
        "--only",
        action="append",
        metavar="NAME[,NAME]",
        help="attempt only these collections, by the names `collect` uses "
        "(sites, owners, sharing, ...). The plan lists the rest as left out",
    )
    run_cmd.add_argument(
        "--device-login",
        action="store_true",
        help="authenticate with a device code, for hosts with no browser",
    )
    run_cmd.add_argument(
        "--tenant-id",
        help=(
            "the directory, as an id or a domain; forwarding takes only the "
            "primary .onmicrosoft.com domain. Required with a certificate"
        ),
    )
    run_cmd.add_argument("--certificate-path", type=Path)
    run_cmd.add_argument("--certificate-password-env", metavar="NAME")
    run_cmd.add_argument("--profile", type=Path, default=None, help=PROFILE_HELP)
    run_cmd.add_argument("--rules", type=Path, default=None, help=RULES_HELP)
    run_cmd.add_argument(
        "--format", choices=("markdown", "json", "html"), default="markdown"
    )
    run_cmd.add_argument("--out", type=Path, help="write the report here")
    run_cmd.add_argument(
        "--bundle",
        type=Path,
        metavar="DIR",
        help="write one folder per run here: the run document, the evidence it "
        "was decided from, and its report. Nothing new is computed",
    )
    run_cmd.add_argument(
        "--fail-on",
        choices=FAIL_ON,
        default="never",
        help=FAIL_ON_HELP,
    )
    run_cmd.add_argument(
        "--dry-run",
        action="store_true",
        help="print the plan and reach no tenant",
    )

    explain = sub.add_parser(
        "explain",
        help="what an outcome means, and what it does not",
    )
    explain.add_argument(
        "outcome",
        metavar="OUTCOME",
        choices=[*explaining.NAMES, "all"],
        help="one of: " + ", ".join(explaining.NAMES) + ", or all",
    )

    doc = sub.add_parser(
        "doctor", help="what is wrong with this installation, before you ask"
    )
    doc.add_argument(
        "--root",
        type=Path,
        default=None,
        help="check content in this directory instead of what is packaged",
    )

    stats = sub.add_parser(
        "stats", help="what a collector managed to see, before evaluating it"
    )
    stats.add_argument("evidence", type=Path)

    validate = sub.add_parser(
        "validate", help="check every rule against the schemas and the invariants"
    )
    validate.add_argument("--rules", type=Path, default=None, help=RULES_HELP)

    evaluate_cmd = sub.add_parser(
        "evaluate", help="run rules against an evidence document"
    )
    evaluate_cmd.add_argument("--rules", type=Path, default=None, help=RULES_HELP)
    evaluate_cmd.add_argument("--evidence", type=Path, required=True)
    evaluate_cmd.add_argument("--profile", type=Path, default=None, help=PROFILE_HELP)
    evaluate_cmd.add_argument(
        "--format", choices=("markdown", "json", "html"), default="markdown"
    )
    evaluate_cmd.add_argument(
        "--bundle",
        type=Path,
        metavar="DIR",
        help="write one folder per run here: the run document, the evidence it "
        "was decided from, and its report. Nothing new is computed, and no "
        "tenant is reached",
    )
    evaluate_cmd.add_argument(
        "--fail-on",
        choices=FAIL_ON,
        default="never",
        help=FAIL_ON_HELP,
    )

    assess = sub.add_parser(
        "assess",
        help="evaluate evidence and write an assessment that can be handed over",
    )
    assess.add_argument("--rules", type=Path, default=None, help=RULES_HELP)
    assess.add_argument("--evidence", type=Path, required=True)
    assess.add_argument("--profile", type=Path, default=None, help=PROFILE_HELP)
    assess.add_argument(
        "--label",
        default=None,
        help=(
            "what to call it. Never used to identify anything: renaming an "
            "assessment does not produce a different one"
        ),
    )
    assess.add_argument(
        "--created-at",
        default=None,
        help=(
            "the timestamp to record, as ISO 8601. Defaults to now. Supply it "
            "to rebuild an assessment byte for byte"
        ),
    )
    assess.add_argument(
        "--out",
        type=Path,
        default=None,
        help="where to write it. Omit to write to stdout",
    )

    verify = sub.add_parser(
        "verify",
        help="check an assessment that arrived, without the engine that made it",
    )
    verify.add_argument("assessment", type=Path)

    report = sub.add_parser(
        "report", help="re-render a stored report, without evaluating anything"
    )
    report.add_argument("report", type=Path)
    report.add_argument(
        "--format", choices=("markdown", "json", "html"), default="markdown"
    )

    inspecting = sub.add_parser(
        "inspect",
        help="answer one question from several collections, over collected evidence",
        description=(
            "Relate evidence that was already collected. Reaches no tenant, so "
            "the same evidence gives the same answer. It reports what the "
            "collections establish together and names what they do not; it is "
            "not an assessment and reaches no outcome."
        ),
        epilog=(
            "Scenarios:\n"
            + "\n".join(
                f"  {name}  {says}. Reads: {', '.join(reads)}"
                for name, (says, _, reads) in scenarios.SCENARIOS.items()
            )
            + "\n\nExample:\n"
            f"  {COMMAND} spo sharing list --evidence-out ev/sharing\n"
            f"  {COMMAND} spo tenant sharing get --evidence-out ev/tenant\n"
            f"  {COMMAND} governance inspect external-access --evidence ev\n\n" + DOCS
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    inspecting.add_argument("scenario", choices=sorted(scenarios.SCENARIOS))
    inspecting.add_argument(
        "--evidence",
        type=Path,
        required=True,
        help="a directory of collected evidence, searched recursively",
    )
    inspecting.add_argument(
        "--format", choices=presenting.FORMATS, default="text", dest="format"
    )
    inspecting.add_argument(
        "--expires-within",
        default="30d",
        metavar="DAYS",
        help="app-exposure only: the window after the collection, in days "
        "(30d). Measured from when the evidence was collected, so the same "
        "evidence always gives the same answer. Default 30d",
    )
    inspecting.add_argument(
        "--policy-id",
        metavar="ID",
        help="ca-coverage only: show one policy, by its identifier",
    )
    inspecting.add_argument(
        "--minimum-owners",
        type=int,
        default=2,
        metavar="N",
        help="ownership only: the number of administrators to compare each "
        "site with. Yours to choose; the engine holds no view. Default 2",
    )
    inspecting.add_argument(
        "--out",
        type=Path,
        dest="inspection_out",
        metavar="FILE",
        help="also write the inspection as JSON here, with the digest of the "
        "evidence it was made from",
    )

    excepted = sub.add_parser(
        "exceptions",
        help="which failures an exception register covers, without changing one",
        description=(
            "Read a verified assessment and an exception register, and say which "
            "failures an exception in force covers, which it does not and why, "
            "and what each exception turned out to cover. No outcome changes: a "
            "failure with an exception is still a failure. Reaches no tenant, "
            "and is measured at the assessment's own time unless --at names "
            "another, so the same two documents always give the same review."
        ),
        epilog=(
            "Exit codes: 0 every failure is covered by an exception in force, "
            "1 at least one is not, 2 a refusal.\n\n"
            "Example:\n"
            f"  {COMMAND} governance assess --evidence ev --out assessment.json\n"
            f"  {COMMAND} governance exceptions --assessment assessment.json "
            "--register exceptions.yaml\n\n" + DOCS
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    excepted.add_argument(
        "--assessment",
        type=Path,
        required=True,
        help="an assessment written by `assess`; it must verify",
    )
    excepted.add_argument(
        "--register",
        type=Path,
        required=True,
        help="an exception register, YAML or JSON, declaring exception-register/1.0.0",
    )
    excepted.add_argument(
        "--at",
        metavar="MOMENT",
        help="measure expiry and approval at this date or moment instead of "
        "the assessment's own time, e.g. 2027-03-01 or 2027-03-01T09:00:00Z",
    )
    excepted.add_argument(
        "--format", choices=("text", "json", "md"), default="text", dest="format"
    )
    excepted.add_argument(
        "--out",
        type=Path,
        dest="review_out",
        metavar="FILE",
        help="also write the review as JSON here",
    )

    collectors = sub.add_parser(
        "collector",
        help="what this engine can collect, and how far each read was proved",
        description=(
            "Discover the collectors. Reaches no tenant: it reads what each "
            "collector declares and what the proof registry records."
        ),
    )
    collector_sub = _documented(
        collectors.add_subparsers(dest="collector_command", required=True)
    )
    collector_list = collector_sub.add_parser(
        "list", help="every collector, with its command, service and state"
    )
    collector_list.add_argument("--format", choices=("text", "json"), default="text")
    collector_describe = collector_sub.add_parser(
        "describe",
        help="one collector: what it reads, what it needs, what was proved",
    )
    collector_describe.add_argument("name", help="a collector name, from `list`")
    collector_describe.add_argument(
        "--format", choices=("text", "json"), default="text"
    )
    collector_test = collector_sub.add_parser(
        "test",
        help=(
            "hold one collector's packaged fixtures to the evidence contract. "
            "Reaches no tenant; what a read would run is `collect SLICE --dry-run`"
        ),
    )
    collector_test.add_argument("name", help="a collector name, from `list`")

    comparing = sub.add_parser(
        "inspect-diff",
        help="what changed between two inspections of the same question",
        description=(
            "Compare two inspections written with `inspect ... --out`. They "
            "must be the same scenario with the same parameters. Reaches no "
            "tenant."
        ),
    )
    comparing.add_argument("before", type=Path, help="an inspection, from --out")
    comparing.add_argument("after", type=Path, help="a later inspection")
    comparing.add_argument("--format", choices=("text", "json"), default="text")

    diff = sub.add_parser(
        "diff", help="what changed between two assessments, and what it does not say"
    )
    diff.add_argument("before", type=Path, help="an assessment, from `assess`")
    diff.add_argument("after", type=Path, help="an assessment, from `assess`")
    diff.add_argument("--format", choices=("markdown", "json"), default="markdown")
    diff.add_argument(
        "--fail-on-regression",
        action="store_true",
        help="exit 1 when any rule left `pass`, naming each on standard error",
    )
    reading = sub.add_parser(
        "migration-read",
        help="read one estate at one moment, as the input a verification is built from",
    )
    reading.add_argument("--drive", required=True, help="the drive to enumerate")
    reading.add_argument("--folder", default=None, help="an item id to start at")
    reading.add_argument("--read-id", required=True)
    reading.add_argument(
        "--taken-at",
        required=True,
        help="when this read was taken, ISO 8601. Supplied rather than read "
        "from the clock: it decides which side of the move this is",
    )
    reading.add_argument(
        "--estate", required=True, help="what was read, as you name it"
    )
    reading.add_argument(
        "--with-versions",
        action="store_true",
        help="one extra request PER ITEM. Without it, version history is out "
        "of scope for this read rather than missing from it",
    )
    reading.add_argument(
        "--with-permissions",
        action="store_true",
        help="one extra request PER ITEM; Graph cannot expand permissions on a "
        "collection. Also carries sharing links",
    )
    reading.add_argument("--out", type=Path, help="write the read here")

    moved = sub.add_parser(
        "migration-verify",
        help="what a move actually moved, from a read taken before it and one "
        "taken after",
    )
    moved.add_argument("baseline", type=Path, help="a read taken BEFORE the move")
    moved.add_argument("verification", type=Path, help="a read taken after it")
    moved.add_argument("--kind", default="unstated", help="what kind of move it was")
    moved.add_argument(
        "--performed-by",
        default=None,
        help="what performed the move, so a reader can see it was not us",
    )
    moved.add_argument("--out", type=Path, help="write the record here")
    moved.add_argument(
        "--report-format",
        choices=("markdown", "html"),
        default=None,
        help="defaults to the report file's own suffix, then markdown",
    )
    moved.add_argument(
        "--report",
        type=Path,
        help="write the readable report here. The record is the evidence and "
        "this is the document; both are delivered and neither replaces the "
        "other",
    )

    login = sub.add_parser(
        "login",
        help="sign in and keep the session for later commands. The only "
        "command that keeps one",
        description="Sign in to one tenant and keep the session, so later "
        "commands do not ask again. The token goes into the operating "
        "system's protected storage; where that cannot be established, "
        "nothing is kept and the login is refused. A certificate signs in by "
        "itself: its connection is recorded and nothing is persisted.",
    )
    login.add_argument(
        "--name", help="what to call this connection. Default: the tenant's name"
    )
    login.add_argument("--client-id", help="an Entra ID app registration")
    login.add_argument("--tenant-url", help="https://<tenant>-admin.sharepoint.com")
    login.add_argument("--site-url")
    login.add_argument(
        "--project",
        type=Path,
        default=None,
        help=(
            f"a project file. Omit to use the nearest {project_file.NAME} "
            f"from here upwards, if there is one"
        ),
    )
    login.add_argument(
        "--device-login", action="store_true", help="sign in with a device code"
    )
    login.add_argument("--tenant-id")
    login.add_argument("--certificate-path", type=Path)
    login.add_argument("--certificate-password-env", metavar="NAME")
    login.add_argument(
        "--dry-run", action="store_true", help="print the command and reach no tenant"
    )
    login.add_argument("--format", choices=("text", "json"), default="text")

    status = sub.add_parser(
        "status",
        help="which connection later commands will use. Reaches no tenant",
        description="Read the local record of connections and say which one "
        "is active. Reaches no tenant, so it says what was recorded at login "
        "and not whether the session still works: `connect` asks the tenant.",
    )
    status.add_argument("--format", choices=("text", "json"), default="text")

    logout = sub.add_parser(
        "logout",
        help="remove a stored session and its record",
    )
    logout.add_argument(
        "--name", help="the connection to remove. Default: the active one"
    )
    logout.add_argument("--all", action="store_true", help="every stored connection")

    connection = sub.add_parser(
        "connection",
        help="the stored connections: list them, choose one, remove one",
    )
    connection_sub = _documented(
        connection.add_subparsers(dest="connection_command", required=True)
    )
    connection_list = connection_sub.add_parser(
        "list", help="every stored connection. Reaches no tenant"
    )
    connection_list.add_argument("--format", choices=("text", "json"), default="text")
    connection_use = connection_sub.add_parser(
        "use", help="make a stored connection the active one. Reaches no tenant"
    )
    connection_use.add_argument("name", metavar="NAME")
    connection_remove = connection_sub.add_parser(
        "remove", help="remove a stored session and its record, as `logout --name`"
    )
    connection_remove.add_argument("name", metavar="NAME")

    contracts = sub.add_parser(
        "contracts",
        help="write the contract bundle a consumer vendors: schemas, models, "
        "samples and a manifest",
    )
    contracts.add_argument(
        "--out",
        required=True,
        type=Path,
        help="a directory to write into: a new or empty one, or one an earlier "
        "`contracts --out` wrote, whose bundle is replaced",
    )

    # ONE NAME FOR THE FORMAT, ON EVERY COMMAND THAT HAS ONE. `--format` stays;
    # `--output` is the same option, so that it is in each command's own help
    # and not only in the documentation. A command where `--output` already
    # names a directory keeps that meaning (`_uniform_output` reads a format
    # word there).
    def _share_format(command: argparse.ArgumentParser) -> None:
        for known in list(command._actions):
            if isinstance(known, argparse._SubParsersAction):
                for nested in known.choices.values():
                    _share_format(nested)
        chosen = next(
            (a for a in command._actions if "--format" in a.option_strings), None
        )
        if chosen is None or "--output" in command._option_string_actions:
            return
        chosen.option_strings.append("--output")
        command._option_string_actions["--output"] = chosen

    for command in list(sub.choices.values()):
        _share_format(command)

    # THE GROUPS. A complete grouped path never reaches these: `main` rewrites it
    # to the flat command first (grouping.py). What arrives here is a group
    # named on its own, asked for help, or followed by something it does not
    # contain, and each of those is answered with what the group holds.
    for group in grouping.GROUPS:
        named = sub.add_parser(group.name, help=group.says, add_help=False)
        named.add_argument("-h", "--help", action="store_true", dest="group_help")
        named.add_argument("rest", nargs="*")

    return parser


# ---------------------------------------------------------------------------
# reading the repository
# ---------------------------------------------------------------------------


def _cmd_list_rules(args) -> int:
    print(inspect_module.list_rules(_rule_source(args).path))
    return 0


def _cmd_show_rule(args) -> int:
    source = _rule_source(args)
    # WHAT READS THE FACTS, said where the rule is read. A rule names its
    # evidence and never its collector, endpoint or permission: those are
    # derived from the collector that produces the evidence, so a second place
    # for them to be wrong does not exist. This prints that derivation.
    feeding = [c for c in _collectors(source.path) if args.rule_id in c["feeds_rules"]]
    acquisition: list[str] = []
    for chosen in feeding:
        acquisition += [
            f"  {chosen['name']}  ({chosen['command']})",
            *_acquisition_lines(chosen, indent="    "),
            "",
        ]
    if not feeding:
        acquisition = [
            "  No collector in this engine produces the facts this rule needs.",
            "  It can still decide from evidence written another way.",
            "",
        ]
    try:
        sys.stdout.write(
            inspect_module.show_rule(source.path, args.rule_id, acquisition=acquisition)
        )
    except KeyError as exc:
        print(str(exc).strip('"'), file=sys.stderr)
        return 2
    return 0


def _report_gaps(outcome) -> None:
    """What the documents themselves say they did not read.

    Read from the artefacts rather than from the exit code, and printed
    whenever it is not empty: a partial collection whose gaps are invisible is
    a complete one as far as the reader is concerned.
    """
    for gap in outcome.incomplete:
        print(f"  {gap}")


def _report_manifest(outcome) -> None:
    """Where the account of this collection was written.

    Named on every path, including the failures. A consumer that has to find it
    by convention is a consumer that will one day look in the wrong place and
    conclude the collection was fine.
    """
    if outcome.manifest_path is not None:
        print(f"  the collection is described in {outcome.manifest_path}")


def _cmd_capabilities(args) -> int:
    """What this engine can do, derived from the objects that do it.

    It reaches no tenant and reads no evidence. The JSON form is the published
    contract a consumer projects; the text form is the same document for
    somebody reading rather than parsing.
    """
    # TWO QUESTIONS, AND THEY ARE NOT THE SAME ONE. The manifest answers "what
    # does this product touch"; `--questions` answers "what can it tell me
    # about my tenant", which is the one somebody has. A count of rules is a
    # count of files.
    document = (
        capabilities.questions(args.rules)
        if args.questions
        else capabilities.manifest(args.rules)
    )
    if args.format == "json":
        print(json.dumps(document, indent=2, ensure_ascii=False))
    elif args.questions:
        print(capabilities.describe_questions(document), end="")
    elif args.domains:
        print(capabilities.describe_domains(document), end="")
    else:
        print(capabilities.describe(document), end="")
    return 0


class AmbiguousIdentity(Exception):
    """The command line names two ways of authenticating, or half of one."""


#: What an Entra ID application registration is: a GUID. Matched here rather
#: than parsed, because nothing in this engine reads inside it.
#: THE IDENTIFIERS THAT ONLY EVER APPEAR IN WRITING. Every one of these is in
#: a specimen somewhere in the manual, which is exactly why a reader can end up
#: sending one to a real directory.
_PLACEHOLDER_IDS = frozenset(
    {
        "11111111-2222-3333-4444-555555555555",
        "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee",
        "00000000-0000-0000-0000-000000000000",
    }
)

_APPLICATION_ID = re.compile(
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


def _application_id(value: str, *, reaches_a_directory: bool = True) -> None:
    """Refuse an identifier that cannot be an application registration.

    BEFORE ANYTHING LEAVES THIS PROCESS. A value of the wrong shape used to
    start PowerShell, open a browser and fail in the directory, so the product's
    own worst error was diagnosed by Microsoft, in a window, outside the
    terminal a person was looking at. Audited on 2026-08-20 against a live
    tenant: `--client-id not-a-guid` reached `AADSTS700016`.

    This engine already holds the rule -- the cheapest place to stop is before
    the network -- and applied it to authentication modes and to nothing else.

    IT PROVES NOTHING ABOUT THE REGISTRATION. A well-formed GUID may name no
    application at all, and that answer needs the directory. What this removes
    is the class of failure the directory should never have been asked about.
    """
    if not _APPLICATION_ID.match(value.strip()):
        raise AmbiguousIdentity(
            f"--client-id is not an application registration: {value!r}. "
            f"An Entra ID application id is a GUID. If you do not have one, "
            f"register an application in your own tenant: PnP.PowerShell has "
            f"shipped no application of its own since 2.12.0."
        )

    # A DOCUMENTATION PLACEHOLDER IS NOT A REGISTRATION, AND THE DIRECTORY
    # SHOULD NEVER BE ASKED ABOUT ONE.
    #
    # The manual prints a specimen of what `connect` reports, and a specimen
    # contains a client id. Somebody copied it, ran it against their own
    # tenant, and met `AADSTS700016: Application with identifier
    # '11111111-2222-3333-4444-555555555555' was not found in the directory` --
    # an error that names their directory and reads as though something is
    # wrong with it. It happened twice in one evening.
    #
    # The GUID is well-formed, so the check above passes it. This is the same
    # principle applied one step further: a failure the directory should not
    # have been asked about is refused before a browser opens.
    #
    # AND ONLY WHERE A DIRECTORY WOULD BE REACHED. `--dry-run` contacts
    # nothing, and a rehearsal that refused the identifier printed in the
    # manual would be this guard making the documented example unusable in the
    # one mode where it is safe.
    if reaches_a_directory and value.strip().lower() in _PLACEHOLDER_IDS:
        raise AmbiguousIdentity(
            f"--client-id is a documentation placeholder: {value!r}. It appears "
            f"in specimens of what this command prints and it is not an "
            f"application in any directory. Register one in your own tenant and "
            f"pass its id."
        )


def _project(args) -> None:
    """Fill the target and the identity from a project file, and say so.

    BEFORE EVERY OTHER REFUSAL. `--client-id` is no longer required by the
    parser, because a project file may hold it; the requirement did not go
    away, it moved to where both sources have been read. A parser that still
    demanded it would refuse a command the file could have completed.

    Which file was read is printed, always. A value that arrived from a file
    the caller did not know about would be the ambient configuration this
    exists instead of, and a message is the difference between the two.
    """
    named = getattr(args, "project", None)
    path = Path(named) if named else project_file.find()
    if path is None:
        return

    found = project_file.load(path)
    filled = found.apply(args)
    if filled:
        # ALWAYS, AND ON STDERR. This was conditional on `--format` being
        # `text`, which silently excluded every command whose formats are named
        # something else: `run` reads a project file found in a parent
        # directory and said nothing about it, which is the ambient
        # configuration this file exists instead of. Observed by walking the
        # journey, 2026-08-21.
        #
        # stderr was always the right stream and makes the condition
        # unnecessary: a consumer parsing a document on stdout is unaffected by
        # a line that never goes there.
        print(f"{path}: {', '.join(filled)}", file=sys.stderr)


def _session(args) -> None:
    """Fill the identity and the tenant from a stored connection, and say so.

    AFTER THE COMMAND LINE AND THE PROJECT FILE, NEVER BEFORE. A connection
    fills what neither of them said. It is used only for the tenant it was
    opened for: a command aimed elsewhere, by an option or by a project file,
    runs without it and is told why, because a session applied to another
    tenant's address is the wrong identity reading the wrong organisation.

    Named explicitly (`--connection`), a mismatch is a refusal instead: the
    caller asked for that connection and silently not using it would run the
    command as somebody else.
    """
    named = getattr(args, "connection", None)
    try:
        store = sessions.load()
    except sessions.SessionError as problem:
        raise AmbiguousIdentity(str(problem)) from problem
    chosen = store.get(named) if named else store.current()
    if named and chosen is None:
        raise AmbiguousIdentity(
            f"no connection named {named}. "
            f"`{COMMAND} connection list` shows what is stored."
        )
    if chosen is None:
        return

    mismatch = None
    for address in (getattr(args, "tenant_url", None), getattr(args, "site_url", None)):
        if address and not chosen.covers(address):
            mismatch = (
                f"it is for {chosen.tenant} and this command is aimed at "
                f"{sessions.tenant_key(address)}"
            )
    given = getattr(args, "client_id", None)
    if given and given.lower() != chosen.client_id.lower():
        mismatch = "this command names a different application registration"
    explicit = getattr(args, "certificate_path", None) or getattr(
        args, "device_login", False
    )
    if mismatch is None and explicit and chosen.method == "interactive":
        mismatch = "this command chose its own sign-in method"
    if mismatch:
        if named:
            raise AmbiguousIdentity(
                f"connection {chosen.name} cannot be used: {mismatch}."
            )
        print(f"connection {chosen.name}: not used, {mismatch}", file=sys.stderr)
        return

    filled = []

    def fill(destination: str, value) -> None:
        if value in (None, False) or not hasattr(args, destination):
            return
        if getattr(args, destination) in (None, False):
            setattr(args, destination, value)
            filled.append(destination)

    fill("client_id", chosen.client_id)
    fill("tenant_url", chosen.tenant_url)
    if chosen.method == "device-code":
        fill("device_login", True)
    if chosen.method == "certificate":
        fill(
            "certificate_path",
            Path(chosen.certificate_path) if chosen.certificate_path else None,
        )
        fill("tenant_id", chosen.tenant_id)
        fill("certificate_password_env", chosen.certificate_password_env)
    # ALWAYS, AND ON STDERR, as a project file is announced: an identity that
    # arrived from somewhere the caller did not type is said out loud.
    print(
        f"connection {chosen.name}: "
        f"{', '.join(sorted(filled)) or 'matches what was given'}",
        file=sys.stderr,
    )


#: What somebody with nothing configured is told, once, with the two things
#: they can do about it. The reason an application registration is needed at
#: all is in the documentation; what a person needs here is the next command.
_NOT_SIGNED_IN = (
    "not signed in: there is no active connection, no --client-id, and no "
    "identity in a project file.\n"
    "  Sign in once, and later commands use it:\n"
    "      {command} login --client-id ID "
    "--tenant-url https://TENANT-admin.sharepoint.com\n"
    "  No application registration yet? One serves every run:\n"
    "      {command} engine setup\n"
    "  It prints the one command that registers it, or registers it on your "
    f"agreement, and writes the id to {project_file.NAME} so it is not repeated."
)


def _authentication(args) -> None:
    """Two modes, and the caller has to have chosen exactly one.

    DELEGATED runs see what one person sees; an APPLICATION with a certificate
    sees what the tenant granted the application. They answer differently, an
    empty result means something different in each, and the evidence records
    which one produced it. A command line that named both, or half of one,
    used to be resolved by whichever branch the script tested first, and the
    run would authenticate as somebody the caller did not choose.

    Refused here rather than in the collector, because the collector reaches a
    tenant and this does not: the cheapest place to stop is before the network.
    """
    client_id = getattr(args, "client_id", None)
    if client_id is None:
        raise AmbiguousIdentity(_NOT_SIGNED_IN.format(command=COMMAND))
    _application_id(client_id, reaches_a_directory=not getattr(args, "dry_run", False))

    certificate = getattr(args, "certificate_path", None)
    device = getattr(args, "device_login", False)
    tenant_id = getattr(args, "tenant_id", None)
    password_env = getattr(args, "certificate_password_env", None)

    if certificate and device:
        raise AmbiguousIdentity(
            "--certificate-path authenticates the application and "
            "--device-login authenticates a person. Choose one."
        )
    if certificate and not tenant_id:
        raise AmbiguousIdentity(
            "--certificate-path needs --tenant-id: an application-only token "
            "is issued by a directory, and the address alone does not name it."
        )
    if tenant_id and not certificate:
        raise AmbiguousIdentity(
            "--tenant-id is for the certificate flow. A delegated sign-in "
            "takes the directory from the address and the person signing in."
        )
    if password_env and not certificate:
        raise AmbiguousIdentity(
            "--certificate-password-env is for the certificate flow, and "
            "there is no certificate here."
        )
    if password_env and not os.environ.get(password_env):
        raise AmbiguousIdentity(
            f"--certificate-password-env names {password_env}, and that "
            f"variable is empty or unset in this shell. The name is passed, "
            f"never the value."
        )
    if certificate and not Path(certificate).exists():
        raise AmbiguousIdentity(f"--certificate-path does not exist: {certificate}")


def _cmd_collect(args) -> int:
    """Read, show what was read, and keep the evidence if asked to.

    TWO SPELLINGS, AND THE EARLIER ONE IS UNCHANGED. `--output <directory>` is
    how this command was always called: it writes evidence there and prints
    the collection's own report, exactly as before. Anything else is the newer
    spelling: what was read is shown on stdout in the format asked for, and
    the evidence is kept only where `--evidence-out` says.

    THE VIEW IS NOT THE EVIDENCE. It is rendered from the documents the
    collection wrote and adds nothing to them; the documents carry the
    provenance and the coverage, and without `--evidence-out` they are not
    kept, which is said every time.
    """
    given, kept = args.output, args.evidence_out
    as_view = given is not None and str(given) in presenting.FORMATS
    if given is not None and not as_view:
        if kept is not None:
            print(
                "collect was given a directory twice: --output "
                f"{given} and --evidence-out {kept}. They mean the same thing; "
                "pass --evidence-out, and --output for the format.",
                file=sys.stderr,
            )
            return 2
        return _collect_evidence(args)

    view = str(given) if as_view else "text"
    if args.dry_run:
        args.output = kept or Path("<a temporary directory>")
        return _collect_evidence(args)
    if kept is not None and kept.is_file():
        print(f"--evidence-out is a directory, and {kept} is a file.", file=sys.stderr)
        return 2

    holder = (
        contextlib.nullcontext(kept)
        if kept
        else tempfile.TemporaryDirectory(prefix="m365g-")
    )
    # Read by the line that names the next step: a temporary directory is gone
    # when this command returns, so that line must not send anybody to it.
    args.evidence_kept = kept is not None
    with holder as where:
        args.output = Path(where)
        started = time.time() - 1
        # The collection's own report is for a person and goes to stderr here,
        # so that stdout is the view and nothing else: a consumer asking for
        # JSON gets JSON.
        with contextlib.redirect_stdout(sys.stderr):
            code = _collect_evidence(args)
        if code == 2:
            # A refusal read nothing and has already said why. A view of
            # nothing, and a note about evidence, would bury the one sentence
            # the caller needs.
            return code
        written = (
            [
                found
                for found in _evidence_documents(args.output)
                if found.stat().st_mtime >= started
            ]
            if args.output.is_dir()
            else []
        )
        documents = [json.loads(found.read_text(encoding="utf-8")) for found in written]
        try:
            shown = presenting.select(documents, args.where, args.sort)
        except ValueError as problem:
            print(f"refusing to filter: {problem}", file=sys.stderr)
            return 2
        if documents and not shown and view == "text":
            # NOT `Nothing was read`. Something was, and none of it matched:
            # the two sentences are about different things, and the first one
            # here would tell an operator their tenant was empty.
            sys.stdout.write("Nothing that was read matches the filter.\n")
        else:
            sys.stdout.write(presenting.render(shown, view))
        if args.where:
            print(
                f"{len(shown)} of {len(documents)} resources shown. The filter "
                "chose what is shown: every resource was read"
                + (", and the evidence kept holds all of them." if kept else "."),
                file=sys.stderr,
            )
    print(
        f"evidence kept in {kept}: the documents this view was made from."
        if kept
        else "evidence NOT kept: this is a view. --evidence-out DIRECTORY keeps "
        "what was read, with its provenance.",
        file=sys.stderr,
    )
    return code


def _collect_evidence(args) -> int:
    # BEFORE ANYTHING REACHES A TENANT. Which identity a run authenticates as
    # decides what an empty result means, and a command line naming two of
    # them, or half of one, used to be settled by whichever branch the script
    # tested first.
    try:
        _project(args)
        _session(args)
        _authentication(args)
    except AmbiguousIdentity as refusal:
        print(f"refusing to run: {refusal}", file=sys.stderr)
        return 2

    chosen = collecting.SLICES[args.slice]

    # PowerShell is what the SharePoint collector runs in, and a Graph slice
    # needs none of it. Asking for it anyway would refuse a collection this
    # installation is perfectly able to perform.
    #
    # A DRY RUN IS REFUSED AFTER IT HAS SAID WHAT IT WOULD DO. It starts no
    # process, and refusing it here hid what a dry run exists to show, the
    # command and the identity, from somebody finding out whether a machine
    # is ready. It still exits 2, as the run would.
    missing = collecting.preflight() if chosen.source == "powershell" else []
    if missing and not args.dry_run:
        print(missing[0], file=sys.stderr)
        return 2

    if chosen.needs_site and not args.site_url:
        print(
            f"collect {args.slice} needs --site-url: the site to read, for "
            f"example --site-url https://TENANT.sharepoint.com/sites/NAME",
            file=sys.stderr,
        )
        return 2
    # `--output` IS A DIRECTORY. ALWAYS. FOR EVERY SLICE.
    #
    # It used to be a directory for a slice that reads many resources and a
    # file for one that reads one, which is one parameter with two meanings
    # decided by which slice was named. The writer had already been fixed to
    # take a directory unconditionally, and this guard was left behind
    # disagreeing with it.
    #
    # AND IT DEPENDED ON WHETHER THE PATH HAPPENED TO EXIST. `is_dir()` is
    # false for a path that is not there yet, so a single-resource slice ran
    # happily the first time, created the directory, and refused on the second
    # run with a message telling the caller to pass a file. The same command
    # twice, two different answers, and neither of them about the tenant.
    if args.output.is_file():
        print(
            f"collect {args.slice} writes one document per resource into a "
            f"directory, so --output is a directory. {args.output} is a file.",
            file=sys.stderr,
        )
        return 2

    if chosen.needs_tenant and not args.tenant_url:
        print(
            f"collect {args.slice} needs --tenant-url, the admin centre. "
            + (
                "The token says which directory the session opened in; the "
                "address is what lets this evidence and SharePoint evidence be "
                "one tenant in an assessment."
                if chosen.source == "graph"
                else "Sharing settings are a tenant property about a site."
            ),
            file=sys.stderr,
        )
        return 2

    # BEFORE THE DRY RUN, so that the plan shows the refusal the run would meet.
    problem = collecting.organization_problem(
        chosen, args.tenant_id, args.certificate_path
    ) or collecting.application_problem(chosen, args.certificate_path)
    if problem:
        print(f"refusing to run: {problem}", file=sys.stderr)
        return 2

    if chosen.source == "graph":
        return _collect_from_graph(args, chosen)

    # Printed as it arrives. `collect sites` against a large tenant used to
    # print nothing for however long it took and then print everything, so the
    # only thing distinguishing a working collection from a hung one was the
    # patience of the person waiting.
    def report(line: str) -> None:
        # TO STDERR, BECAUSE A PIPELINE REDIRECTING STDOUT WANTS THE RESULT.
        # This was a bare `print`, so a collection's progress landed in
        # whatever file somebody was capturing, to be found later by a parser
        # that failed on a line saying which slice was running.
        UI.progress(line)

    outcome = collecting.run_slice(
        args.slice,
        client_id=args.client_id,
        output=args.output,
        site_url=args.site_url,
        tenant_url=args.tenant_url,
        device_login=args.device_login,
        tenant_id=args.tenant_id,
        certificate_path=args.certificate_path,
        certificate_password_env=args.certificate_password_env,
        count_unique_scopes=args.count_unique_scopes,
        period=args.period,
        dry_run=args.dry_run,
        on_progress=None if args.dry_run else report,
    )

    if args.dry_run:
        print(outcome.stdout)
        # WHICH IDENTITY, AS THE GRAPH DRY RUN SAYS IT. The command line holds
        # the answer only for somebody who knows which of its arguments decide
        # it, and who signs in decides what the run may read.
        print(f"\nusing {_powershell_identity(args, chosen)}.", flush=True)
        if missing:
            print(f"\nnot run here: {missing[0]}", file=sys.stderr)
            return 2
        return 0

    return _report_collection(args, chosen, outcome)


def _powershell_identity(args, chosen) -> str:
    """Who a PowerShell collection signs in as, said before it does.

    A person signs in through the registration `--client-id` names only where
    the collector hands it to its module: the Exchange and licensing modules
    sign a person in through their own application, and saying otherwise
    names an application the sign-in never uses.
    """
    if args.certificate_path:
        return (
            f"an application-only sign-in from {args.certificate_path} for "
            f"application {args.client_id} in directory {args.tenant_id}"
        )
    through = chosen.delegated_through or f"application {args.client_id}"
    return (
        "a delegated sign-in"
        + (" by device code" if args.device_login else "")
        + f", as whoever signs in through {through}"
        + (
            f"; --client-id {args.client_id} is not used"
            if chosen.delegated_through
            else ""
        )
    )


#: Every slice this engine collects over Microsoft Graph, by the name on the
#: command line. A slice reaches this table by being a Graph slice, and the
#: registry in `collecting` says which those are: a name in one and not the
#: other is a defect a test reports rather than a silent no-op.
GRAPH_SLICES = {
    conditional_access.NAME: conditional_access,
    tenant_governance.NAME: tenant_governance,
    guests.NAME: guests,
    applications.NAME: applications,
    groups.NAME: groups,
    service_principals.NAME: service_principals,
}


def _collect_from_graph(args, chosen) -> int:
    """The Graph half of `collect`.

    A token in the environment is spent first, and reaches no directory to get
    another. Without one, the token is minted from the registration's
    certificate, or, with no certificate, obtained by signing in as a person
    through the registration, for the scopes this collector declares. Without
    a token, and without what either of those needs, it is a refusal with the
    command that produces one, not a stack trace.

    The project file is not read again here: `collect` resolved it before
    choosing a slice, and reading it twice would report the same file twice to
    somebody who has already been told.
    """
    try:
        _authentication(args)
    except AmbiguousIdentity as refusal:
        print(f"refusing to run: {refusal}", file=sys.stderr)
        return 2

    # WHICH GRAPH SLICE, AND NOT THE ONLY ONE ANY MORE. This dispatched to
    # Conditional Access by name because it was the only Graph collector there
    # was, and the second one would have silently collected the first. The
    # module is chosen from the slice the caller asked for, so a third costs a
    # line here rather than a defect nobody sees until the evidence is wrong.
    module = GRAPH_SLICES[args.slice]

    token = os.environ.get(graph_slice.TOKEN_VARIABLE, "")

    if args.dry_run:
        # THE MODULE'S OWN PLAN, NOT A GUESS AT ITS SHAPE. This read `AREAS`
        # and `SINGLE`, which two of the six Graph collectors declare: the
        # other four raised AttributeError, so a dry run, the one thing that
        # must work before anything is authorised, ended in a traceback.
        paths = list(module.PLAN)
        # WHICH IDENTITY, SAID BEFORE THE RUN RATHER THAN AFTER. A dry run
        # that named only the environment variable left a caller with a
        # certificate believing the command could not work.
        if token:
            identity = f"the token in {graph_slice.TOKEN_VARIABLE}, which is set"
        elif getattr(args, "certificate_path", None):
            identity = (
                f"an application-only token minted from {args.certificate_path} "
                f"for application {getattr(args, 'client_id', '') or '(none)'} "
                f"in directory {getattr(args, 'tenant_id', '') or '(none)'}"
            )
        elif getattr(args, "client_id", None) and args.tenant_url:
            identity = (
                "a delegated token for "
                + ", ".join(chosen.permissions)
                + f", as whoever signs in through application {args.client_id}"
            )
        else:
            identity = (
                f"no identity: {graph_slice.TOKEN_VARIABLE} is not set and no "
                "--certificate-path was given"
            )
        print(
            f"collect {args.slice} would read, in one session:\n"
            + "\n".join(f"  GET {path}" for path in paths)
            + f"\n\nusing {identity}."
        )
        return 0

    if not token:
        # THE APPLICATION REGISTRATION THIS ENGINE ALREADY HOLDS.
        #
        # Every PowerShell collector authenticates as an application with a
        # certificate; the Graph half demanded a token pasted in by a person,
        # so half the engine ran on a schedule and half ran when somebody
        # remembered. The environment variable stays first -- a caller holding
        # a token spends that one and reaches no directory to get another --
        # and the certificate is what happens when there is none.
        application = _application_from(args)
        delegated = (
            not application.complete
            and not getattr(args, "certificate_path", None)
            and bool(getattr(args, "client_id", None))
            and bool(args.tenant_url)
        )
        if delegated:
            # AS THE PERSON, THROUGH THE REGISTRATION ALREADY IN USE. Without
            # a certificate and with an application registration, a Graph
            # read signs in the way a SharePoint read does: a session kept by
            # `login` answers silently, and anybody else is asked. Only the
            # scopes this collector declares are requested.
            try:
                token = graph_token.acquire_delegated(
                    client_id=args.client_id,
                    tenant_url=args.tenant_url,
                    scopes=tuple(chosen.permissions),
                    device_login=bool(getattr(args, "device_login", False)),
                )
            except graph_token.Unavailable as refusal:
                print(f"refusing to run: {refusal}", file=sys.stderr)
                return 2
        elif not application.complete:
            print(
                f"collect {args.slice} reads Microsoft Graph and never creates "
                f"a credential. Either put a token you already hold in "
                f"{graph_slice.TOKEN_VARIABLE}, or give it the application "
                f"registration the other collectors use: --client-id, "
                f"--tenant-id and --certificate-path.\n\n{graph_slice.HOW}",
                file=sys.stderr,
            )
            return 2
        else:
            try:
                token = graph_token.acquire(application)
            except graph_token.Unavailable as refusal:
                print(f"refusing to run: {refusal}", file=sys.stderr)
                return 2

    def report(line: str) -> None:
        UI.progress(line)

    outcome = module.run(
        token=token,
        output=args.output,
        tenant_url=args.tenant_url,
        client_id=args.client_id,
        on_progress=report,
    )
    if outcome.stderr:
        print(outcome.stderr, file=sys.stderr)
    return _report_collection(args, chosen, outcome)


#: One token per `run`, because minting it twice is signing in twice.
_MINTED: dict[int, str] = {}


def _graph_token_for(args) -> str:
    """A Graph token for this invocation: the one exported, or one minted once.

    THE ENVIRONMENT FIRST, ALWAYS. A caller holding a token spends that one and
    reaches no directory to get another, which is the difference between using
    an authorization and requesting a new one.
    """
    held = os.environ.get(graph_slice.TOKEN_VARIABLE, "")
    if held:
        return held
    key = id(args)
    if key not in _MINTED:
        _MINTED[key] = graph_token.acquire(_application_from(args))
    return _MINTED[key]


def _capabilities_for(args) -> set[str] | None:
    """Which collectors the selected rules need, or None for all of them.

    THE JOIN IS THE CAPABILITY MANIFEST'S, not a guess from evidence paths. A
    capability declares which rules consume it, so the collectors a selection
    needs are the capabilities naming those rules -- the same answer a consumer
    gets from the published manifest, which is what makes the plan it shows and
    the run that happens the same thing.

    None where no profile was given: a run with no selection is a run of
    everything, and narrowing it would quietly change what `run` means.
    """
    if getattr(args, "profile", None) is None:
        return None

    # RESOLVED THE WAY THE EVALUATION RESOLVES IT. This read the argument as a
    # path, so `--profile sharing` -- a packaged name -- was not found, the
    # plan was not narrowed, and every collector ran for a selection of two
    # rules. `_profile_source` reads a packaged name first and refuses a name
    # nobody can resolve, before anything reaches a tenant.
    profile = _profile_source(args).path
    try:
        selected = load_profile(profile).get("rules")
    except (DocumentError, OSError):
        # A profile that cannot be read is refused further down, by the code
        # that owns that message. Narrowing on a guess here would be worse.
        return None

    if not selected:
        # A profile with no `rules` key selects every rule, so it needs every
        # collector. Reading that as "none" would collect nothing at all.
        return None

    wanted = set(selected)
    manifest = capabilities.manifest(getattr(args, "rules", None))
    return {
        capability["name"]
        for capability in manifest["capabilities"]
        if wanted & set(capability.get("consumed_by") or [])
    }


def _application_from(args) -> graph_token.Application:
    """The application registration named on the command line, if it is there.

    One reading of these five arguments, shared by the command that mints a
    token and the planner that decides whether one can be minted. Two readings
    is how `run` and `collect` came to disagree about whether this machine
    could reach Microsoft Graph.
    """
    return graph_token.Application(
        client_id=getattr(args, "client_id", "") or "",
        tenant_id=getattr(args, "tenant_id", "") or "",
        certificate_path=getattr(args, "certificate_path", "") or "",
        tenant_url=getattr(args, "tenant_url", "") or "",
        certificate_password_env=getattr(args, "certificate_password_env", "") or "",
    )


def _report_collection(args, chosen, outcome) -> int:
    """What a collection produced, in the vocabulary of its four states.

    Shared by both collectors on purpose. The state, the gaps, the manifest and
    the evaluation line are facts about a collection rather than about the
    process that performed it, and a second copy here would be the second place
    where `partial` quietly starts meaning something else.
    """
    state = outcome.state

    if state is collecting.State.FAILED:
        print(
            f"\ncollection failed after {outcome.seconds:.1f}s. Nothing was "
            f"written to the tenant; a collector has no write path.",
            file=sys.stderr,
        )
        _explain_failure(outcome)
        _report_manifest(outcome)
        return 1

    if state is collecting.State.CANCELLED:
        # What was already written stays, and says what it covers. Deleting it
        # would throw away a reading somebody may still want, and keeping it
        # silently would let it pass for a complete one.
        print(
            f"\ncancelled after {outcome.seconds:.1f}s. "
            f"{len(outcome.written)} evidence documents were already written "
            f"and are kept; they describe only what had been read by then.",
            file=sys.stderr,
        )
        _report_gaps(outcome)
        _report_manifest(outcome)
        return 1

    if state is collecting.State.PARTIAL:
        # NOT A FAILURE, and the exit code says so. A collection that reached
        # part of an estate produced evidence worth exactly that part, and
        # rules over it answer `unknown` where the gap could change them.
        print(
            f"\n{len(outcome.written)} evidence documents in "
            f"{outcome.seconds:.1f}s, and the collection is PARTIAL."
        )
        _report_gaps(outcome)
        if outcome.returncode != 0:
            print(
                "  the collector stopped before finishing; what it had already "
                "written is above",
            )
        print(
            "\nEvaluating this is valid. Where the gap could change an answer, "
            "a rule returns `unknown` rather than a pass."
        )
    else:
        print(f"\n{len(outcome.written)} evidence documents in {outcome.seconds:.1f}s.")
    _report_manifest(outcome)
    print(_next_step(args, chosen))
    return 0


def _next_step(args, chosen) -> str:
    """The command that reads what a collection wrote, as it can be run.

    Named rather than assumed: the pairing between a collection and the rules
    that read it is the difference between a report and a wall of `unknown`
    for facts nobody requested.

    THREE WAYS THIS LINE WAS WRONG, each proved by running what it printed:

    - the profile was a path, `profiles/<name>.yaml`, which resolves from no
      installed copy and not from the root of the engine's own checkout, and
      `evaluate` refuses a profile it cannot resolve with exit 2. The packaged
      name resolves from anywhere;
    - a view that kept nothing named the temporary directory its evidence was
      written to, which is gone by the time anybody reads the line. It names
      the directory `--evidence-out` would keep, as the line after it says;
    - a collection no rule reads was told to evaluate against every rule. For
      the agent inventory that is sixteen `unknown` results, so the line names
      the slice's consumer instead.
    """
    if not chosen.produces_findings:
        return f"No rule reads this evidence: it is for {chosen.consumed_by}."
    where = args.output if getattr(args, "evidence_kept", True) else "DIRECTORY"
    return (
        f"Evaluate with:  {COMMAND} evaluate --profile {chosen.profile} "
        f"--evidence {where}"
    )


def _cmd_connect(args) -> int:
    """Reach a tenant, and say what was established.

    The other half of `doctor`. That one answers whether this installation is
    sound; nothing answered whether the application registration in front of
    you can reach the tenant in front of you, and as whom — which was found out
    several minutes into a collection, from a failure that looked like a tenant
    problem rather than a consent problem.
    """
    # THE THING THEY LEFT OUT, BEFORE THE THING THEY MISTYPED. Both refusals
    # are correct and only one of them is about what the caller did: somebody
    # who omitted the address is told about the address, not about the identity
    # they also passed.
    _project(args)
    try:
        _session(args)
    except AmbiguousIdentity as refusal:
        print(f"refusing to run: {refusal}", file=sys.stderr)
        return 2
    if not args.site_url and not args.tenant_url:
        print(
            "connect needs --tenant-url or --site-url: an address to reach.",
            file=sys.stderr,
        )
        return 2

    try:
        _authentication(args)
    except AmbiguousIdentity as refusal:
        print(f"refusing to run: {refusal}", file=sys.stderr)
        return 2

    for problem in collecting.preflight():
        print(problem, file=sys.stderr)
        return 2

    # Printed as it arrives, and this one is not a convenience. A device-code
    # sign-in prints a code somebody has to read off the screen, so buffering
    # would ask a person to wait for something they had already been shown.
    def report(line: str) -> None:
        if args.format != "text":
            return
        shown = connecting.readable(line)
        if shown is not None:
            # STILL STDERR, AND THE DEVICE CODE TOO. A code somebody reads off
            # the screen is the clearest case of something meant for a person
            # rather than for a pipe, and a run whose stdout is captured must
            # still show it to whoever is sitting there.
            UI.progress(shown)

    established = connecting.connect(
        client_id=args.client_id,
        site_url=args.site_url,
        tenant_url=args.tenant_url,
        device_login=args.device_login,
        dry_run=args.dry_run,
        certificate_path=str(args.certificate_path) if args.certificate_path else None,
        tenant_id=args.tenant_id,
        certificate_password_env=args.certificate_password_env,
        on_progress=None if args.dry_run else report,
    )

    if args.dry_run:
        print(established.output[0])
        return 0

    if args.format == "json":
        # The contract, not a rendering of the object. A consumer validates this
        # against `connection/1.0.0` and deserialises it, exactly as it does for
        # every other document this engine writes.
        print(json.dumps(connecting.document(established), indent=2))
    else:
        print()
        sys.stdout.write(connecting.describe(established))

    return 0 if established.reach is connecting.Reach.ESTABLISHED else 1


def _cmd_run(args) -> int:
    """A configured target to a report, without learning what a slice is.

    IT COMPOSES; IT DECIDES NOTHING NEW. Every step here is a command that
    already exists, called in the order somebody would have called them, and
    the reason it exists is that choosing among ten slices is a decision this
    engine can make from the target it was given. Asking a person to make it
    before they have seen one finding is asking them to learn the architecture
    in order to use the tool.

    A COLLECTION THAT FAILED DOES NOT END THE RUN. Six of fifty-three sites
    refusing a collector is a fact about coverage, not a reason to produce
    nothing; the manifest carries what each collection turned out to be, and
    the report is built over what was actually gathered.
    """
    try:
        _project(args)
        _session(args)
        _authentication(args)
    except AmbiguousIdentity as refusal:
        print(f"refusing to run: {refusal}", file=sys.stderr)
        return 2

    only = None
    if args.only:
        only = {name.strip() for given in args.only for name in given.split(",")}
        only.discard("")
        unknown = sorted(only - set(collecting.SLICES))
        if unknown:
            print(
                f"--only names no collection called {', '.join(unknown)}. "
                f"The names are: {', '.join(sorted(collecting.SLICES))}",
                file=sys.stderr,
            )
            return 2

    steps = running.plan(
        site_url=args.site_url,
        tenant_url=args.tenant_url,
        # A TOKEN THIS RUN COULD MINT COUNTS AS A TOKEN IT HAS.
        #
        # This asked only whether one was already exported, so `run` skipped
        # every Graph slice while `collect` -- given the identical arguments --
        # minted one from the certificate and collected. The operator supplied
        # everything needed and the one command meant to take a target to a
        # report silently dropped half the engine, including every rule about
        # the directory. The plan then said `no token`, which was true and read
        # as though nothing could be done about it.
        has_graph_token=bool(os.environ.get(graph_slice.TOKEN_VARIABLE))
        or _application_from(args).complete,
        # Asked before the plan is printed rather than after it is acted on.
        # The same check runs below before anything reaches a tenant; what
        # changed is that a dry run no longer promises what it would refuse.
        has_powershell=not collecting.preflight(),
        # WHAT THIS RUN'S SELECTION ACTUALLY NEEDS. Without it a profile naming
        # one rule still read every surface the target reaches, which is a
        # request against somebody's directory that they did not make.
        needed=_capabilities_for(args),
        only=only,
        tenant_id=args.tenant_id,
        certificate=bool(args.certificate_path),
    )
    doing = running.attempted(steps)
    sys.stderr.write(
        running.describe(
            steps,
            certificate=bool(args.certificate_path),
            token=bool(os.environ.get(graph_slice.TOKEN_VARIABLE)),
        )
    )
    # What this run's selection needs and this machine could not attempt. A
    # target's own scope (no site, no admin address), a collection no selected
    # rule reads and the operator's `--only` are printed in the plan and are not
    # here: they are choices about what to ask, and this is what was asked and
    # not read.
    not_attempted = [
        f"{step.name}: not attempted, {step.because}"
        for step in steps
        if step.planned
        in (
            running.Planned.NO_TOKEN,
            running.Planned.NO_ORGANIZATION,
            running.Planned.NO_APPLICATION_SIGN_IN,
        )
    ]

    if not doing:
        # THE REASON THE PLAN GAVE, NOT ONE REASON FOR EVERY PLAN. This always
        # said the target named no address, including when it named both and
        # every collection was refused for a missing token, a missing
        # PowerShell or a profile no collector feeds.
        reasons = {step.planned for step in steps}
        if reasons <= {running.Planned.NO_SITE, running.Planned.NO_TENANT}:
            print(
                "\nnothing to collect: the target names neither a site nor an "
                "admin address. Add one to the project file, or pass --site-url "
                "or --tenant-url.",
                file=sys.stderr,
            )
        else:
            print(
                "\nnothing to collect: no collection in the plan above can run "
                "here, for the reason printed beside each. Nothing was read.",
                file=sys.stderr,
            )
        return 2

    if args.dry_run:
        return 0

    for problem in collecting.preflight():
        print(problem, file=sys.stderr)
        return 2

    for step in doing:
        print(f"\ncollecting {step.name}", file=sys.stderr, flush=True)
        # ONE DIRECTORY PER SLICE, AND IT IS NOT TIDINESS.
        #
        # Every slice named a document after the resource it read, so nine
        # slices reading one site all wrote `<site>.json` into one directory
        # and the last one won. Eight families of evidence were collected from
        # a real tenant and thrown away between being written and being
        # assessed, and the report over what survived looked complete.
        #
        # AND THE ACCOUNTING SAID THE OPPOSITE OF WHAT HAPPENED. What a slice
        # wrote is computed as the paths present afterwards minus the paths
        # present before; a slice overwriting another's file adds no path, so
        # it was reported as having written nothing and the run called it
        # `failed`. The collector had printed the file name and `Done.` two
        # lines above.
        #
        # Found by running `run --bundle` against a tenant. Every slice passes
        # on its own, which is why nothing had ever seen this.
        into = args.output / step.name
        into.mkdir(parents=True, exist_ok=True)
        progress = lambda line: print(f"  {line}", file=sys.stderr, flush=True)  # noqa: E731
        if step.slice.source == "graph":
            # THE GRAPH SLICES RUN HERE TOO, and until now they could not.
            #
            # `run_slice` is the PowerShell path and refuses anything else, so
            # every Graph slice reaching this line would have been refused --
            # and before that the planner skipped them, so none ever reached
            # it. Two halves of one omission, and together they meant the one
            # command that takes a target to a report never read the directory:
            # no authorization policy, no privileged roles, no authentication
            # methods, and thirteen rules that could not appear in a report
            # somebody ran the official way.
            try:
                graph = _graph_token_for(args)
            except graph_token.Unavailable as refusal:
                print(f"  {step.name}: {refusal}", file=sys.stderr)
                not_attempted.append(f"{step.name}: no token, {refusal}")
                continue
            outcome = GRAPH_SLICES[step.name].run(
                token=graph,
                output=into,
                tenant_url=args.tenant_url,
                client_id=args.client_id,
                on_progress=progress,
            )
        else:
            outcome = collecting.run_slice(
                step.name,
                client_id=args.client_id,
                output=into,
                site_url=args.site_url,
                tenant_url=args.tenant_url,
                device_login=args.device_login,
                tenant_id=args.tenant_id,
                certificate_path=args.certificate_path,
                certificate_password_env=args.certificate_password_env,
                on_progress=progress,
            )
        # Reported, never fatal. What a collection turned out to be is carried
        # in its own manifest, and a run that stopped at the first refusal
        # would throw away every slice that did work.
        print(f"  {step.name}: {outcome.state}", file=sys.stderr)
        if outcome.state is not collecting.State.COMPLETED:
            not_attempted.append(f"{step.name}: {outcome.state.value}")

    # From here it is `evaluate`, on the evidence just gathered. The arguments
    # it reads are set rather than a second implementation of it: two ways to
    # evaluate would eventually disagree, and the one nobody tested would win.
    args.evidence = args.output
    try:
        runs, documents = _evaluate_all(args)
    except _Refused:
        return 2
    if not runs:
        print(f"{args.output}: nothing was collected", file=sys.stderr)
        return 2

    report = _render_many(RunSet(runs, documents=documents), args.format)
    if args.out:
        args.out.write_text(report, encoding="utf-8")
        print(f"\n{args.out}", file=sys.stderr)
    elif not args.bundle:
        sys.stdout.write(report)

    # ONE FOLDER, AND NOTHING IN IT THIS RUN DID NOT ALREADY PRODUCE. The run
    # documents existed only in memory: they were computed, wrapped in a run set,
    # rendered, and dropped. That is why nothing in the world had ever written a
    # workspace the desktop product could open - not a missing arrangement, an
    # unwrapping that had never had a reason to exist.
    if args.bundle:
        try:
            written = bundling.write(
                args.bundle,
                runs,
                documents,
                args.format,
                run_set=RunSet(runs, documents=documents).to_dict(),
            )
        except bundling.BundleError as refusal:
            print(f"refusing to write the bundle: {refusal}", file=sys.stderr)
            return 2
        print(f"\n{written}: {len(runs)} run(s)", file=sys.stderr)

    # THE VERTICAL RECORDS WHAT ITS OWN STEPS PRODUCED. `collect` acquires and
    # writes evidence and may claim only that; `run` evaluated and possibly
    # bundled, and the drafts each slice left behind are raised from what those
    # steps actually did rather than from having been asked to do them.
    #
    # Without this the record a run leaves cannot reach the top of the ladder
    # by any route except somebody editing the field the ladder derives from,
    # which is the arrangement the proof registry exists to end.
    _raise_the_proof_drafts(args.output, runs, bundle=args.bundle)

    return _exit_for(runs, args.fail_on, not_attempted)


def _raise_the_proof_drafts(output, runs, *, bundle) -> None:
    """Upgrade each slice's draft with what this run can ATTRIBUTE to it.

    Two of the five stages are attributable here and one is not, and the
    difference is a fact about the evidence rather than a shortcut.

    `bundle` is attributable. The artefact was written from these runs, and a
    slice whose evidence is under this output contributed to them.

    `assessment` is NOT, and this is the second time the same shape has turned
    up. A rule decides about a RESOURCE, and evidence documents are composed by
    resource before evaluation, so a result cannot be traced back to the
    collector whose fact it read. The evidence's own provenance does not close
    the gap either: eleven SharePoint slices all publish `spo-collector`. So a
    run may record that rules were evaluated over a set including this slice's
    evidence -- an attempt -- and a person confirms from the report whether a
    rule decided anything from THIS slice's facts. Writing `proven` here would
    be the command certifying its own reach.

    `consumer` is never raised here and cannot be: somebody independent opening
    the artefact is the one stage this software is not in a position to
    observe, and a program that certified it would be certifying itself.

    Failure is silent by design. The evidence and the report are what the
    command exists for, and a run that reached a directory is not thrown away
    because a record beside it could not be rewritten.
    """
    from m365_governance import live_proof

    evaluated = bool(runs)

    # THE IDENTITY OF WHAT WAS BUNDLED, COMPUTED FROM WHAT WAS BUNDLED.
    #
    # `bundle: proven` used to be raised from a boolean -- did this run write a
    # bundle -- which says an artefact exists and never which one, so nothing
    # above it could ever be shown to be about the same artefact. The digest is
    # taken from the directory this run actually produced.
    # READ FROM THE ARTEFACT, NOT RECOMPUTED BESIDE IT. The bundle declares its
    # own identity when the producer closes it, and that declaration is what a
    # consumer will read and repeat. A record computing its own value here
    # would be a second answer to the same question, and the day the two
    # disagree the record would say a consumer opened something it did not.
    digest = ""
    if bundle is not None:
        try:
            manifest = json.loads(
                (bundle / "manifest.json").read_text(encoding="utf-8")
            )
            digest = str(manifest.get("bundle_digest") or "")
        except (OSError, ValueError):
            digest = ""

    for draft_path in sorted(output.glob("*/**/live-proof-draft.json")):
        try:
            draft = json.loads(draft_path.read_text(encoding="utf-8"))
            raised = live_proof.upgrade_after_a_run(
                draft, evaluated=evaluated, bundled=bool(bundle), artifact_digest=digest
            )
            draft_path.write_text(
                json.dumps(raised, indent=2, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
        except (OSError, ValueError):
            continue


#: ONE VOCABULARY FOR TWO COMMANDS. `run` said `nothing` and `evaluate` said
#: `never` for the same setting, and their help disagreed about what
#: `unresolved` counts while both were read by the function below. Both words
#: are accepted by both commands, because a pipeline already written with
#: either must keep working; `never` is the one the help names.
FAIL_ON = ("never", "nothing", "fail", "unresolved")
FAIL_ON_HELP = (
    "exit 1 on findings: `fail` on any fail, `unresolved` on any fail, "
    "unknown, invalid-evidence or error, and on anything that was asked for "
    "and not read. `never` (also spelt `nothing`) exits 0 whatever was found"
)


def _not_read(runs: list[Run]) -> list[str]:
    """Every area an evidence document says was asked for and not read."""
    found = []
    for run in runs:
        unavailable = (run.coverage or {}).get("unavailable") or {}
        for area in sorted(unavailable):
            state = (unavailable[area] or {}).get("state") or "not read"
            found.append(f"{area} on {identity.readable(run.resource)}: {state}")
    return found


def _exit_for(
    runs: list[Run], fail_on: str, not_attempted: list[str] | None = None
) -> int:
    """One reading of `--fail-on`, shared by `evaluate` and `run`.

    WHAT WAS NOT READ IS UNRESOLVED, AND A RULE THAT NEVER RAN IS NOT A PASS.
    The gate counted results and nothing else, so a refused area that left no
    resource for a rule to run on exited 0 under `unresolved`: the report said
    `0 rules evaluated` and `Not collected`, and the pipeline reading the code
    was told nothing was left unresolved. Observed with the packaged
    conditional access refusal, where the policies were denied and none of the
    three rules over them had anything to decide. An area a document records
    as requested and unavailable is unresolved now, and so is a collection the
    run needed and could not make, which `not_attempted` names.
    """
    counts = {outcome.value: 0 for outcome in Outcome}
    for run in runs:
        for key, value in run.counts().items():
            counts[key] += value
    if fail_on == "fail" and counts[Outcome.FAIL.value]:
        return 1
    if fail_on == "unresolved":
        unread = _not_read(runs) + list(not_attempted or [])
        if unread:
            print(
                "unresolved: asked for and not read, so no rule decided it:\n"
                + "\n".join(f"  - {line}" for line in unread),
                file=sys.stderr,
            )
            return 1
        unresolved = (
            counts[Outcome.FAIL.value]
            + counts[Outcome.UNKNOWN.value]
            + counts[Outcome.INVALID_EVIDENCE.value]
            + counts[Outcome.ERROR.value]
        )
        if unresolved:
            return 1
    return 0


#: How to obtain the one input nothing works without. It is a single command,
#: it is documented by PnP, and until now this product named neither: the only
#: instruction anywhere was "register an Entra ID app, or use one your tenant
#: already has", which is the hardest step described as an aside.
#:
#: ONE LINE, BECAUSE IT IS PASTED INTO POWERSHELL. It was printed broken over
#: lines ending in a backslash, which PowerShell does not read as a
#: continuation: the first line ran alone and the parameters failed as
#: commands of their own.
#:
#: THE PERMISSIONS ARE NAMED, BECAUSE THE DEFAULT IS NOT READ-ONLY. Without
#: them PnP asks for AllSites.FullControl, Group.ReadWrite.All,
#: User.ReadWrite.All and TermStore.ReadWrite.All. Which ones are named, and
#: why, is said once, beside `setting_up.SHAREPOINT_PERMISSIONS`.
REGISTRATION = setting_up.registration_command("<your-tenant>.onmicrosoft.com")


def _cmd_setup(args) -> int:
    """Set this machine up, and write down the target once.

    `D90`: A PERSON WHO IS NOT AN ADMINISTRATOR INSTALLS THE COMMAND LINE AND
    RUNS THIS, and reaches a first report without knowing what Entra ID,
    PnP.PowerShell or an application registration is. In a terminal it does the
    steps: it installs or updates PowerShell 7 and PnP.PowerShell when the
    person agrees, asks for the SharePoint address, and obtains the application
    registration, registering it when the person is an administrator and agrees,
    or preparing the request an administrator acts on when they are not.

    THE ONE WRITE is that registration, made in `setting_up.register` and
    nowhere else, only on explicit agreement. Without a terminal nothing is
    asked and nothing is agreed: a pipeline gets the report and the commands,
    unless `--install` or `--register` says otherwise.
    """
    # `doctor`'s own report, whole. A second rendering of the same checks would
    # be a second thing to keep true, and the two would disagree the first time
    # a check was added to one of them.
    text, healthy = doctor_module.report()
    sys.stdout.write(text)

    if not healthy:
        print(
            "\nSetup stops here: the environment is not sound yet, and a "
            "project file naming a tenant would be the least of the problems.",
            file=sys.stderr,
        )
        return 2

    asker = setting_up.Asker(
        interactive=setting_up.interactive(),
        install=args.install,
        register=args.register,
    )
    guided = asker.interactive or args.install or args.register

    def say(message: str) -> None:
        print(message, file=sys.stderr)

    pwsh = None
    if guided:
        pwsh = setting_up.ensure_powershell(asker, say)
        if pwsh:
            setting_up.ensure_pnp(pwsh, asker, say)

    if not args.site_url and not args.tenant_url and asker.interactive:
        answer = asker.ask(
            "\nYour SharePoint address (for example contoso, or "
            "https://contoso.sharepoint.com): "
        )
        found = setting_up.target_from(answer) if answer else None
        if found:
            args.tenant_url, args.site_url = found
        elif answer:
            say(f"{answer} is not a SharePoint address.")

    if not args.client_id and not guided:
        print(
            "\nNext: an application registration.\n\n"
            "  Every connection needs one, and there is no default: "
            "PnP.PowerShell has\n"
            "  shipped no application of its own since 2.12.0. One "
            "registration serves\n"
            "  every run. Run setup in a terminal and it registers it for you "
            "when you are\n"
            "  an administrator, or prepares the request for one. Or, in "
            "PowerShell:\n\n"
            f"    {REGISTRATION}\n\n"
            "  It prints the id it registered. Then run this again with it:\n\n"
            f"    {COMMAND} setup --client-id <id> "
            "--tenant-url https://<tenant>-admin.sharepoint.com\n"
        )
        # Not a failure. The environment is sound and the person has been told
        # the one thing they did not have; exiting non-zero would report a
        # broken installation to a pipeline that has none.
        return 0

    if not args.client_id:
        tenant = (
            args.tenant_id
            if args.tenant_id and "." in args.tenant_id
            else setting_up.tenant_domain(args.tenant_url, args.site_url)
        )
        target = " ".join(
            f"--{name} {value}"
            for name, value in (
                ("tenant-url", args.tenant_url),
                ("site-url", args.site_url),
            )
            if value
        )
        if not tenant:
            say(
                "setup needs the SharePoint address to obtain a registration: "
                "--tenant-url https://<tenant>-admin.sharepoint.com"
            )
            return 2
        pick = "1"
        if asker.interactive and not args.register:
            print(
                "\nAn application registration is needed, once for the whole "
                "organisation:\n\n"
                "  1  register it now: you are an administrator, and a browser "
                "opens to sign in and consent\n"
                "  2  it already exists: enter its id\n"
                "  3  you are not an administrator: prepare the request for one\n"
            )
            pick = asker.ask("Choose 1, 2 or 3: ") or "3"
        if pick == "2":
            entered = asker.ask("Its id: ")
            if setting_up.GUID.fullmatch(entered):
                args.client_id = entered
            else:
                say(f"{entered or 'nothing'} is not an application id.")
                return 2
        elif pick == "1":
            if not pwsh:
                say(
                    "Registering needs PowerShell 7 and PnP.PowerShell, which are "
                    "not ready yet."
                )
                return 2
            agreed = asker.agree(
                f'Register "{args.application_name}" in {tenant}, with SharePoint '
                "AllSites.FullControl and Microsoft Graph User.Read?",
                flag=args.register,
            )
            try:
                args.client_id = setting_up.register(
                    pwsh,
                    tenant,
                    agreed=agreed,
                    name=args.application_name,
                    device_login=args.device_login,
                )
                print(f"\nRegistered {args.application_name}: {args.client_id}")
            except setting_up.RegistrationFailed as failure:
                say(f"\nThe registration did not complete: {failure}.")
                if failure.kind == "exists":
                    say(
                        "Use its id: run setup again and choose 2, or pass --client-id."
                    )
                    return 2
                if failure.kind != "not-administrator":
                    return 1
                pick = "3"
        if pick == "3" or not args.client_id:
            request = setting_up.administrator_request(
                args.out.with_name("m365-governance-admin-request.txt"),
                tenant,
                target,
                args.application_name,
            )
            print(
                f"\nWrote {request}. Send it to an administrator of your "
                "organisation: it says what to run and why.\n"
                "When they send back the id:\n\n"
                f"    m365-governance setup --client-id <id> {target}\n"
            )
            return 0

    try:
        # `setup` writes a project file and reaches nothing.
        _application_id(args.client_id, reaches_a_directory=False)
    except AmbiguousIdentity as refusal:
        print(f"refusing to write: {refusal}", file=sys.stderr)
        return 2

    if not args.site_url and not args.tenant_url:
        print(
            "setup needs --tenant-url or --site-url: a project file with no "
            "target names nothing to assess.",
            file=sys.stderr,
        )
        return 2

    if args.out.exists() and not args.force:
        print(
            f"{args.out} already exists. It carries a target somebody chose, "
            f"and overwriting it silently would repoint every later run. "
            f"Pass --force to replace it.",
            file=sys.stderr,
        )
        return 2

    args.out.write_text(_project_text(args), encoding="utf-8")
    print(f"\nWrote {args.out}\n")
    if asker.interactive and asker.agree(
        "Check that this identity can reach the tenant now (m365-governance connect)?"
    ):
        return main(["connect", "--project", str(args.out)])
    print("Next:\n")
    print(f"  {COMMAND} connect        # prove the identity can work here")
    print(f"  {COMMAND} run            # collect, assess and report\n")
    return 0


def _project_text(args) -> str:
    """The project file, written for a person to read and edit afterwards.

    NO CREDENTIAL IS EVER WRITTEN HERE, and the header says so in the file
    rather than only in the documentation: this file is committed, copied into
    tickets and pasted into chats, and the person who would put a password in
    one is not reading the manual at that moment.
    """
    lines = [
        f"# Written by `{COMMAND} setup`. Edit it freely.",
        "#",
        "# NO SECRET BELONGS IN THIS FILE. It is committed, copied into tickets",
        "# and pasted into chats. A certificate password is named here by the",
        "# environment variable that holds it, never by its value.",
        "",
        "[target]",
    ]
    if args.tenant_url:
        lines.append(f'tenant_url = "{args.tenant_url}"')
    if args.site_url:
        lines.append(f'site_url = "{args.site_url}"')
    lines += ["", "[identity]", f'client_id = "{args.client_id}"']
    if args.tenant_id:
        lines.append(f'tenant_id = "{args.tenant_id}"')
    if args.certificate_path:
        lines.append(f'certificate_path = "{args.certificate_path}"')
    if args.certificate_password_env:
        lines.append(f'certificate_password_env = "{args.certificate_password_env}"')
    return "\n".join(lines) + "\n"


def _cmd_explain(args) -> int:
    sys.stdout.write(explaining.explain(args.outcome))
    return 0


def _cmd_doctor(args) -> int:
    text, healthy = doctor_module.report(args.root.resolve() if args.root else None)
    sys.stdout.write(text)
    return 0 if healthy else 1


def _cmd_inspect(args) -> int:
    """One composed scenario over evidence that was already collected."""
    if not args.evidence.is_dir():
        print(
            f"{args.evidence} is not a directory of evidence. Collect first, "
            f"with --evidence-out, and point --evidence at where it was kept.",
            file=sys.stderr,
        )
        return 2
    _says, build, reads = scenarios.SCENARIOS[args.scenario]
    documents = scenarios.load(args.evidence)
    if not documents:
        print(
            f"no evidence document was found under {args.evidence}. This "
            f"scenario reads: {', '.join(reads)}.",
            file=sys.stderr,
        )
        return 2
    options = {}
    if args.scenario == "app-exposure":
        found = re.fullmatch(r"(\d+)d?", args.expires_within)
        if not found or int(found.group(1)) < 1:
            print(
                "--expires-within takes a number of days, such as 30d.",
                file=sys.stderr,
            )
            return 2
        options["expires_within_days"] = int(found.group(1))
    if args.scenario == "ca-coverage" and args.policy_id:
        options["policy_id"] = args.policy_id
    if args.scenario == "ownership":
        if args.minimum_owners < 1:
            print("--minimum-owners must be at least 1.", file=sys.stderr)
            return 2
        options["minimum_owners"] = args.minimum_owners
    inspection = build(documents, **options)
    if args.inspection_out:
        args.inspection_out.parent.mkdir(parents=True, exist_ok=True)
        args.inspection_out.write_text(
            json.dumps(inspection, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(f"inspection written to {args.inspection_out}", file=sys.stderr)
    if args.format == "json":
        sys.stdout.write(json.dumps(inspection, indent=2, ensure_ascii=False) + "\n")
    elif args.format == "text":
        sys.stdout.write(scenarios.as_text(inspection))
    else:
        headers, rows = scenarios.as_table(inspection)
        sys.stdout.write(presenting.tabulate(headers, rows, args.format))
    return 0


#: How a live validation state reads to a person. The contract value is shown
#: beside it, so the word never replaces what it stands for.
#: What each live state says, keyed by the value the capability manifest
#: publishes. The keys were spelt as the proof registry spells them, with an
#: underscore, so a collector in either middle state would have printed its
#: bare value and been counted as verified; and the sentence for
#: `negative-only` said a directory had refused it, which is not what
#: docs/LIVE-VALIDATION.md, the owner of the vocabulary, says the state means.
_VERIFIED = {
    "none": "contract-tested only: it has not read a directory",
    "negative-only": (
        "it ran against a directory and found nothing to report: reporting "
        "something is unproved"
    ),
    "provider-only": "its transport read a directory; this collector did not",
    "partial": "read a directory for some of what it covers",
    "full": "read a directory",
}

#: The states in which the collector's own path read a directory and returned
#: what it reads: what `tenant_verified` says.
_READ_A_DIRECTORY = ("partial", "full")


def _collectors(rules: Path | None = None) -> list[dict]:
    """Every collector, with the command that runs it and where it stands.

    `rules` is the set whose consumers are derived: the packaged one unless a
    caller read its rules from somewhere else, so that `rule show --rules DIR`
    names the collectors that feed the rules it is showing."""
    by_name = {c["name"]: c for c in capabilities.manifest(rules)["capabilities"]}
    commands = {
        entry["collection"]: entry["command"]
        for entry in reference.build()["commands"]
        if "collection" in entry
    }
    out = []
    for name, chosen in collecting.SLICES.items():
        entry = by_name.get(name, {})
        collector = entry.get("collector", {})
        state = collector.get("live_validation_state", "none")
        out.append(
            {
                "name": name,
                "command": commands.get(name, f"{COMMAND} collect {name}"),
                "service": chosen.domain or entry.get("produces", {}).get("workload"),
                "source": chosen.source,
                "describes": chosen.describes,
                "reads": list(collector.get("reads") or chosen.reads),
                "permissions": list(collector.get("permissions") or [])
                or ["not-established"],
                # What each kind of sign-in needs, as the manifest publishes it:
                # the list above cannot say which sign-in holds which.
                "access": collector.get("access") or access.published(name),
                "needs": [
                    flag
                    for flag, wanted in (
                        ("--site-url", chosen.needs_site),
                        ("--tenant-url", chosen.needs_tenant),
                    )
                    if wanted
                ],
                "feeds_rules": list(entry.get("consumed_by") or []),
                "consumer": chosen.consumed_by,
                "live_validation_state": state,
                "tenant_verified": state in _READ_A_DIRECTORY,
                "proof_stages": (collector.get("proof") or {}).get("stages", {}),
                "limitations": [
                    limit
                    for record in live_proof.records(name)
                    for limit in record.get("limitations", [])
                ],
                # EACH RUN'S LIMITS UNDER THAT RUN. The list above merges every
                # record, so a limit an early run wrote, which a later run
                # discharged, read as a limit of the proof that stands. It stays
                # as it was for a reader of this JSON; the text reads these.
                "runs": [
                    {
                        "observed_at": record.get("observed_at", ""),
                        "reached": _reached(record.get("stages") or {}),
                        "limitations": list(record.get("limitations", [])),
                    }
                    for record in sorted(
                        live_proof.records(name),
                        key=lambda r: str(r.get("observed_at", "")),
                        reverse=True,
                    )
                ],
                "validation": dict(collector.get("validation") or {}),
            }
        )
    return sorted(out, key=lambda c: (str(c["service"]), c["name"]))


def _reached(stages: dict) -> str:
    """How far one recorded run got, in the proof registry's own words.

    The last stage proven before the first one that was not, walking through a
    stage that does not exist for the capability rather than stopping at it."""
    reach = None
    for stage in live_proof.STAGES:
        state = stages.get(stage, "not-attempted")
        if state == "proven":
            reach = stage
        elif state != "not-applicable":
            break
    if reach:
        return f"proven through {reach}"
    first = live_proof.STAGES[0]
    return f"{first} {stages.get(first, 'not-attempted')}"


def _runs(observed: list[dict]) -> str:
    """The runs of one kind of sign-in, with an authorization caveat kept."""
    if not observed:
        return "no run of this kind recorded"
    return "run " + ", ".join(
        f"{run['observed_at']} ({run['authorization']})"
        if run.get("authorization")
        else run["observed_at"]
        for run in observed
    )


def _acquisition_lines(
    chosen: dict, indent: str = "  ", between: list[str] | None = None
) -> list[str]:
    """What one collector reads, with what, and how far a directory proved it.

    ONE RENDERING, TWO READERS. `collector describe` prints it for a collector
    and `rule show` prints it for every collector a rule decides from, so the
    permission a rule needs is never typed a second time: it is the
    collector's, read from the same catalogue entry."""
    state = chosen["live_validation_state"]
    person, application = (chosen["access"][kind] for kind in access.KINDS)
    return [
        f"{indent}Service      {chosen['service']} ({chosen['source']})",
        f"{indent}Reads        {'; '.join(chosen['reads']) or 'not recorded'}",
        # PER KIND OF SIGN-IN. One `Permissions` line described two
        # identities, and was right for one of them at best.
        f"{indent}Person       {access.summary(person)}",
        f"{indent}             through {person['signs_in_through']}; "
        f"{_runs(person['observed'])}",
        f"{indent}Application  {access.summary(application)}",
        f"{indent}             {_runs(application['observed'])}",
        f"{indent}Needs        {' '.join(chosen['needs']) or 'the connection only'}",
        *(between or []),
        f"{indent}State        {state}: {_VERIFIED.get(state, state)}",
        f"{indent}Proof        "
        + ", ".join(f"{k} {v}" for k, v in chosen["proof_stages"].items()),
    ]


def _collector_contract_test(chosen: dict) -> int:
    """Hold one collector's packaged fixtures to the evidence contract.

    A CONTRACT TEST, AND IT SAYS SO IN EVERY LINE THAT COULD BE MISREAD. It
    validates the fixtures this collector is shaped like against the contract
    each declares, and renders the view an operator would see. Every fixture
    it uses is named with its origin from the fixture register: most are
    `synthetic`, and a `sanitized-observation` was taken from a tenant read and
    stripped of it. Nothing here reaches a tenant, and a pass is a statement
    about the shape of this collector's evidence and never about a directory.

    WHETHER THE COLLECTOR HAS READ A DIRECTORY is a separate line, taken from
    the proof registry and printed apart, so that the two are never one
    result.
    """
    root = packaged("fixtures")
    registered = {
        entry["path"]: entry
        for entry in json.loads(
            (root.parent / "fixture-registry.json").read_text(encoding="utf-8")
        )["fixtures"]
    }
    slice_ = collecting.SLICES[chosen["name"]]
    names = [slice_.shaped_like, *slice_.also_shaped_like]
    print(f"CONTRACT TEST  {chosen['name']}  ({chosen['command']})")
    print("  Fixtures only. No tenant is reached and none was read for this.\n")
    failed = 0
    for name in names:
        found = sorted(root.rglob(f"{name}.json"))
        if not found:
            print(f"  ✗ {name}: no packaged fixture of that name")
            failed += 1
            continue
        path = found[0]
        relative = f"fixtures/{path.relative_to(root).as_posix()}"
        origin = registered.get(relative, {}).get("origin", "unclassified")
        document = json.loads(path.read_text(encoding="utf-8"))
        problems = validate_evidence_document(document, relative)
        try:
            presenting.render([document], "text")
            rendered = True
        except Exception:  # noqa: BLE001 - any failure to render is the finding
            rendered = False
        if problems or not rendered or origin == "unclassified":
            failed += 1
            print(f"  ✗ {name}  [{origin}]")
            for problem in problems[:5]:
                print(f"      {problem.location}: {problem.message}")
            if not rendered:
                print("      the view could not be rendered from it")
            if origin == "unclassified":
                print("      it is not in the fixture register")
        else:
            print(f"  ✓ {name}  [{origin}]  valid against its contract; view renders")
    state = chosen["live_validation_state"]
    print(
        f"\nCONTRACT       {len(names) - failed} of {len(names)} fixtures hold"
        f"\nTENANT         {state}: {_VERIFIED.get(state, state)}"
        "\n               (from the proof registry; this test did not establish it)"
    )
    return 1 if failed else 0


def _cmd_collector(args) -> int:
    """Discover the collectors. Reads declarations and the proof registry."""
    known = _collectors()
    if args.collector_command == "list":
        if args.format == "json":
            print(json.dumps(known, indent=2, ensure_ascii=False))
            return 0
        width = max(len(c["command"]) for c in known)
        service = None
        for c in known:
            if c["service"] != service:
                service = c["service"]
                print(f"\n{service}")
            state = c["live_validation_state"]
            print(f"  {c['command'].ljust(width)}  {_VERIFIED.get(state, state)}")
        # ONE COUNT PER STATE. The middle two were counted as having read a
        # directory for part of what they cover, which neither has.
        counts = {state: 0 for state in _VERIFIED}
        for c in known:
            counts[c["live_validation_state"]] += 1
        told = [
            f"{counts['full']} read a directory",
            f"{counts['partial']} read one for part of what they cover",
        ]
        if counts["provider-only"]:
            told.append(f"{counts['provider-only']} only through their transport")
        if counts["negative-only"]:
            told.append(f"{counts['negative-only']} found nothing to report there")
        told.append(f"{counts['none']} did not")
        print(
            f"\n{len(known)} collectors: {', '.join(told)}. "
            f"`{COMMAND} collector describe NAME` says what each reads and what "
            "its proof did not cover."
        )
        return 0

    chosen = next((c for c in known if c["name"] == args.name), None)
    if chosen is None:
        near = ", ".join(c["name"] for c in known)
        print(
            f"{args.name} is not a collector. The collectors are: {near}.",
            file=sys.stderr,
        )
        return 2
    if args.collector_command == "test":
        return _collector_contract_test(chosen)
    if args.format == "json":
        print(json.dumps(chosen, indent=2, ensure_ascii=False))
        return 0
    lines = [
        f"{chosen['name']}  ({chosen['command']})",
        f"  {chosen['describes']}.",
        "",
        *_acquisition_lines(
            chosen,
            between=[
                f"  Feeds rules  {', '.join(chosen['feeds_rules']) or 'none'}",
                f"  Read by      {chosen['consumer']}",
            ],
        ),
    ]
    # WHAT THE SOURCES LEAVE OPEN, per kind of sign-in, with the pages that
    # say it: a permission somebody is asked to grant is checkable or it is
    # an assertion.
    lines += ["", f"  What the sources say, read {chosen['access']['checked']}:"]
    for kind, label in (
        ("delegated", "As a person"),
        ("application", "As the application"),
    ):
        found = chosen["access"][kind]
        lines.append(f"    {label}: {found['requirement']}. {found['gap']}".rstrip())
        lines += [f"      {source}" for source in found["sources"]]
    # THE SECOND SURFACE, in the capability map's words, so the two never say
    # it differently: what the same facts could be read from, whether they
    # were compared, and what a comparison found.
    validation = chosen["validation"]
    lines += [
        "",
        f"  Second surface: {validation.get('second_surface') or 'none named'} "
        f"({validation.get('second_surface_state') or 'not-yet-established'}).",
    ]
    for label, key in (
        ("Where the two disagreed", "divergence"),
        ("Representation checked", "representation_checked"),
        ("Known limitation", "limitation"),
    ):
        if validation.get(key):
            lines.append(f"  {label}: {validation[key]}.")
    if chosen["runs"]:
        lines += ["", "  What each run did not cover, newest first:"]
        for run in chosen["runs"]:
            heading = f"    {run['observed_at'] or 'undated'}, {run['reached']}"
            lines.append(heading if run["limitations"] else f"{heading}: none named")
            lines += [f"      - {limit}" for limit in dict.fromkeys(run["limitations"])]
    elif not chosen["tenant_verified"]:
        lines += ["", "  No directory has answered this read."]
    print("\n".join(lines))
    return 0


def _inspection_problems(data: dict) -> list[str]:
    """What is wrong with a file read as an inspection, against inspection/1.0.0."""
    from .registry import RegistryError
    from .validator import _registry

    if data.get("$schema") != scenarios.SCHEMA:
        return [f"$schema: declares {data.get('$schema')!r}, not {scenarios.SCHEMA}"]
    try:
        return _registry().problems(data)
    except RegistryError as refusal:
        return [str(refusal)]


def _cmd_exceptions(args) -> int:
    """Which failures a register covers. Reads two files and nothing else."""
    try:
        document = load_evidence(args.assessment).data
    except DocumentError as refusal:
        print(f"refusing to review: {refusal}", file=sys.stderr)
        return 2
    if "canonical" not in document:
        print(
            f"refusing to review: {args.assessment} is not an assessment. "
            f"Write one with `{COMMAND} governance assess --out FILE`.",
            file=sys.stderr,
        )
        return 2
    try:
        register = excepting.load_register(args.register)
        result = excepting.review(document, register, at=args.at)
    except excepting.Refused as refusal:
        print(f"refusing to review: {refusal}", file=sys.stderr)
        return 2

    if args.review_out:
        args.review_out.parent.mkdir(parents=True, exist_ok=True)
        args.review_out.write_text(
            json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
    if args.format == "json":
        sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    elif args.format == "md":
        sys.stdout.write(excepting.as_markdown(result))
    else:
        sys.stdout.write(excepting.as_text(result))
    return 1 if excepting.uncovered(result) else 0


def _cmd_inspect_diff(args) -> int:
    """What changed between two inspections. Reads two files and nothing else."""
    loaded = []
    for path in (args.before, args.after):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as problem:
            print(
                f"{path} could not be read as an inspection: {problem}", file=sys.stderr
            )
            return 2
        # HELD TO THE CONTRACT IT DECLARES. Two keys were the whole check, so a
        # file with `rows` and `scenario` and anything else in them was compared
        # as if this engine had written it, and a comparison could be fed back
        # in as one of its own sides.
        problems = (
            _inspection_problems(data)
            if isinstance(data, dict)
            else ["<root>: not an object"]
        )
        if problems or data.get("comparison"):
            print(
                f"{path} is not an inspection. Write one with "
                f"`{COMMAND} governance inspect <scenario> --out FILE`.",
                file=sys.stderr,
            )
            for problem in problems[:5]:
                print(f"  {problem}", file=sys.stderr)
            return 2
        loaded.append(data)
    try:
        result = scenarios.difference(*loaded)
    except scenarios.NotComparable as refusal:
        print(f"refusing to compare: {refusal}", file=sys.stderr)
        return 2
    if args.format == "json":
        sys.stdout.write(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(scenarios.difference_as_text(result))
    return 0


def _cmd_stats(args) -> int:
    sys.stdout.write(inspect_module.stats(args.evidence))
    return 0


# ---------------------------------------------------------------------------
# producing a result
# ---------------------------------------------------------------------------


def _cmd_validate(args) -> int:
    source = _rule_source(args)
    problems = validate_rules(source.path)
    if not problems:
        count = len(list(source.path.rglob("*.yaml")))
        print(f"{count} rules validated. No problems found.")
        return 0
    for problem in sorted(problems, key=lambda p: (p.layer, p.location, p.code)):
        print(problem, file=sys.stderr)
    print(f"\n{len(problems)} problems.", file=sys.stderr)
    return 1


def _render(run: Run, fmt: str) -> str:
    if fmt == "json":
        return to_json(run)
    if fmt == "html":
        return to_html(run)
    return to_markdown(run)


def _render_many(run_set: RunSet, fmt: str) -> str:
    """The run-set envelope, in whichever format was asked for.

    Every format renders the same run set, so `report` and `evaluate` cannot
    disagree about a tenant depending on the flag that was passed.
    """
    if fmt == "json":
        return many_to_json(run_set)
    if fmt == "html":
        return many_to_html(run_set)
    return many_to_markdown(run_set)


def _rule_source(args) -> Source:
    """Where the rules come from, and a refusal that names the real problem.

    A `--rules` pointing at a directory that is not there used to arrive at the
    caller as "the rules do not validate. Run `m365g validate`",
    because a missing directory and a malformed rule both come back as a
    problem from the same function. That sends a person to inspect rules that
    are fine, and the one thing they will not check is the path they just
    typed.
    """
    supplied = getattr(args, "rules", None)
    if supplied is not None and not Path(supplied).is_dir():
        raise DocumentError(
            f"--rules {supplied}: not a directory. Nothing was read, so no "
            f"rule failed to validate. Omit --rules to use the set that "
            f"shipped with this version."
        )
    return resolve("rules", supplied)


class ProfileNotFound(Exception):
    """A profile nobody can resolve. Never a silent full evaluation.

    A REFUSAL, SO EXIT 2. This was a `SystemExit` carrying its message, which
    Python turns into exit 1, the code the first-run contract reserves for a
    negative result: a pipeline read "a finding" where nothing had been read.
    `main` prints the message and returns 2."""


def _profile_source(args) -> Source:
    """A packaged name first, then a path, and an error if neither.

    THIS FAILED OPEN AND IT WAS PROVEN. `--profile sharing` was read as a
    relative path, the path did not exist, the selection was skipped, and every
    rule ran: thirteen instead of two, eleven of them reporting `unknown` about
    facts nobody asked for. `unknown` is this product's most trusted state, and
    producing it from a bug is worse than an error.

    The same mistake was printed by the tool itself after a collection, and
    reached a consumer's fixture generator, so two fixtures documented as
    different scenarios were byte-identical in rule set.

    A selection contract must be total. An unresolvable name stops the run and
    names what exists.
    """
    supplied = getattr(args, "profile", None)
    packaged = resolve("profiles", None).path

    if supplied is None:
        return Source(path=packaged / "default.yaml", origin="package")

    by_name = packaged / f"{supplied}.yaml"
    if by_name.exists():
        return Source(path=by_name, origin="package")

    as_path = Path(supplied)
    if as_path.exists():
        return Source(path=as_path, origin="external")

    known = ", ".join(sorted(p.stem for p in packaged.glob("*.yaml")))
    raise ProfileNotFound(
        f"\nno profile {str(supplied)!r}.\n"
        f"  packaged profiles: {known}\n"
        f"  or give a path to a profile file.\n"
        f"Refusing to run: evaluating every rule instead of the ones you asked "
        f"for would report facts nobody requested as `unknown`.\n"
    )


def _load_rules_for(args) -> list[dict]:
    rules = [loaded.data for loaded in load_rules(_rule_source(args).path)]
    profile = _profile_source(args).path
    if profile.exists():
        # A profile with no `rules` key selects everything. Reading that as an
        # empty selection would silently evaluate nothing.
        selected = load_profile(profile).get("rules")
        if selected:
            rules = [r for r in rules if r["id"] in selected]
    return rules


def _evidence_documents(path: Path) -> list[Path]:
    """Every evidence document under `--evidence`. A manifest is not one.

    The exclusion is by name and it is deliberate: a collection manifest is a
    `.json` file sitting among the documents it describes, and validating it as
    evidence would refuse a whole evaluation over a document that is not
    evidence and never claimed to be.
    """
    if path.is_dir():
        return sorted(
            found for found in path.rglob("*.json") if collecting.is_evidence(found)
        )
    if not path.exists():
        # Named here rather than left to the loader, because at this point the
        # caller may have meant either a document or a directory of them, and
        # a message that guessed one of the two would send half of them looking
        # for the wrong mistake.
        raise DocumentError(f"{path}: no such file or directory")
    return [path]


def _report_collections(evidence: Path) -> None:
    """What the collections that produced this evidence say about themselves.

    CONSERVATIVE ON PURPOSE. Where a manifest exists it is used, because the
    collection said what it did. Where none exists nothing is claimed: evidence
    collected before this contract, or exported from elsewhere, carries no
    account of its own completeness, and inventing one here would be the engine
    reporting a gap it never measured as an absence of gaps.
    """
    found = collecting.manifests(evidence)
    if not found:
        return

    short = [m for m in found if m.get("state") != "completed"]
    if not short:
        print(
            f"{len(found)} collections produced this evidence, all complete.",
            file=sys.stderr,
        )
        return

    print(
        f"{len(found)} collections produced this evidence, {len(short)} of them "
        f"incomplete. What follows is bounded by what was read:",
        file=sys.stderr,
    )
    for manifest in short:
        name = manifest.get("slice", {}).get("name", "?")
        print(f"  {name}: {manifest.get('state')}", file=sys.stderr)
        for reason in manifest.get("because", []):
            print(f"    {reason}", file=sys.stderr)


def _set_aside_classes(profile_path: Path) -> set[str]:
    """Which classes a profile moves down the page.

    Never which it removes. A profile that could drop a resource could hide a
    library holding 60,000 unique scopes because SharePoint calls it plumbing,
    and the whole point of classifying was to reduce noise without losing
    facts.
    """
    if not profile_path.exists():
        return set()
    return set(load_profile(profile_path).get("set_aside_classes") or [])


class _Refused(Exception):
    """Something was already printed to stderr and the command is over."""


def _evaluate_all(args) -> tuple[list[Run], list[dict]]:
    """Every evidence document under `--evidence`, evaluated.

    Shared by `evaluate` and `assess` so the two cannot disagree about what a
    run is. The documents come back alongside the runs because an assessment
    carries the evidence whole, and reading it a second time from disk would
    let the two halves describe different bytes.
    """
    problems = validate_rules(_rule_source(args).path)
    if problems:
        print(
            "refusing to evaluate: the rules do not validate. "
            f"Run `{COMMAND} validate`.",
            file=sys.stderr,
        )
        raise _Refused

    rules = _load_rules_for(args)
    aside = _set_aside_classes(_profile_source(args).path)

    # Before the results, not after. What was read bounds everything that
    # follows, and a bound printed underneath a conclusion arrives too late to
    # change how the conclusion is read.
    _report_collections(args.evidence)

    documents = []
    for path in _evidence_documents(args.evidence):
        data = load_evidence(path).data
        problems = validate_evidence_document(data, str(path))
        if problems:
            for problem in problems:
                print(problem, file=sys.stderr)
            print(
                f"\nrefusing to evaluate {path}: the evidence does not match "
                f"the schema. This is a defect in the collector, not a finding "
                f"about the resource.",
                file=sys.stderr,
            )
            raise _Refused
        documents.append(data)

    # ONE RESOURCE, HOWEVER MANY COLLECTORS DESCRIBED IT.
    # `collect` writes a document per slice and a run set holds a run per
    # resource, and between those two correct decisions there was nothing: two
    # slices of one site produced two documents and `assess` refused them. The
    # only way through was to merge the files by hand, which is evidence edited
    # between the command that wrote it and the command that reads it.
    #
    # The composition is for EVALUATION. `documents` stays as it was, so the
    # assessment still carries what each collector actually wrote.
    try:
        composed = composing.composed(documents)
    except composing.Conflict as clash:
        print(f"refusing to evaluate: {clash}", file=sys.stderr)
        raise _Refused from clash

    # WITHOUT A PROFILE, THE SCOPE IS WHAT WAS COLLECTED.
    # `default.yaml` selects every rule, and against a slice's evidence that
    # means evaluating questions the collection never asked: the first real
    # tenant run produced 742 unknowns out of 795, each one saying only that
    # this document does not carry that evidence. A caller who names a profile
    # has chosen; a caller who names none gets the questions their evidence can
    # speak to, and `--profile default.yaml` still asks everything.
    # The DEFAULT profile, not the resolution: `_profile_source` returns
    # `default.yaml` when nothing was supplied, and default.yaml is every rule.
    # Its own docstring names this failure -- evaluating every rule reports
    # facts nobody requested as `unknown` -- and closes the case where a
    # profile name does not resolve. The case where none was given stayed open.
    scoped = getattr(args, "profile", None) is None
    runs = []
    for data, attributed in composed:
        run = evaluate(rules, data, only_collected=scoped)
        run.set_aside = run.resource_class in aside
        run.rule_source = _rule_source(args).describe()
        # The table the composition builds and used to discard. Carried on the
        # run because the question it answers -- which observation supports
        # this finding -- is asked of the artefact long after every process
        # here has exited.
        run.attribution = attributed
        runs.append(run)
    return runs, documents


def _cmd_evaluate(args) -> int:
    try:
        runs, documents = _evaluate_all(args)
    except _Refused:
        return 2

    # THE PORTABLE FOLDER WAS ONLY REACHABLE THROUGH A TENANT. `--bundle` was
    # born on `run`, which collects first, so the one shape the desktop product
    # opens could not be produced from evidence that already existed -- a
    # previous collection, a pipeline, a colleague's export, a frozen fixture.
    # Somebody holding perfectly good evidence had to go back and touch the
    # tenant again to obtain the packaging, which is a coupling between what
    # was read and how it is carried, and those are different questions.
    #
    # ONE WRITER, CALLED FROM BOTH PLACES. `run` reaches this by setting
    # `args.evidence` to what it just collected and evaluating that; the folder
    # it writes and the folder written here are the same bytes from the same
    # function, because a second implementation of a format is a second
    # definition of it, and the one nobody tested wins.
    if getattr(args, "bundle", None):
        try:
            written = bundling.write(
                args.bundle,
                runs,
                documents,
                args.format,
                run_set=RunSet(runs, documents=documents).to_dict(),
            )
        except bundling.BundleError as refusal:
            print(f"refusing to write the bundle: {refusal}", file=sys.stderr)
            return 2
        print(f"{written}: {len(runs)} run(s)", file=sys.stderr)
        return _exit_for(runs, args.fail_on)

    # The shape follows what was asked for, not how many files happened to be
    # there. A directory with one document in it today and three tomorrow must
    # not change the shape of what a pipeline parses. A directory is always a
    # run set; a single file is always one run. Building the set here, once, is
    # also where two documents about the same resource are refused, before any
    # format sees them.
    if not args.evidence.is_dir():
        sys.stdout.write(_render(runs[0], args.format))
    else:
        sys.stdout.write(_render_many(RunSet(runs, documents=documents), args.format))

    return _exit_for(runs, args.fail_on)


def _cmd_assess(args) -> int:
    """Evaluate, and package the result so somebody else can check it.

    The difference from `evaluate` is not the format. An assessment carries the
    evidence it was decided from, the versions that decided it, and digests
    over all of it, so a person who receives one can establish that nothing
    moved without having this engine or trusting whoever sent it.
    """
    try:
        runs, documents = _evaluate_all(args)
    except _Refused:
        return 2
    if not runs:
        print(f"{args.evidence}: no evidence documents", file=sys.stderr)
        return 2

    # From the clock only here, at the boundary. `build` takes it as a value so
    # that the same inputs produce the same bytes: an assessment whose digest
    # moved because time passed would be unverifiable by construction, and
    # `--created-at` is what makes rebuilding one possible.
    created_at = args.created_at or datetime.now(UTC).isoformat(
        timespec="seconds"
    ).replace("+00:00", "Z")

    try:
        document = assessment.build(
            RunSet(runs, documents=documents),
            documents,
            engine_version=__version__,
            created_at=created_at,
            label=args.label,
        )
    except assessment.Mismatch as exc:
        # Not a traceback and not a finding: the manifest would have said
        # something this evidence does not support, and the caller needs the
        # sentence rather than the stack.
        print(f"refusing to assemble an assessment: {exc}", file=sys.stderr)
        return 2

    text = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
        manifest = document["canonical"]["manifest"]
        print(f"{manifest['assessment_id']}  {args.out}", file=sys.stderr)
    else:
        sys.stdout.write(text)
    return 0


def _cmd_migration_read(args) -> int:
    """One estate, one moment, one authenticated session.

    The token is spent, never acquired. Every dimension this read carries comes
    from the same session: an interactive sign-in per dimension is the mistake
    this product already measured once, and repeating it here would multiply it
    by the number of things worth comparing.
    """
    token = os.environ.get(migration_graph_token := "M365_GOVERNANCE_GRAPH_TOKEN")
    if not token:
        print(
            f"{migration_graph_token} is not set. This command spends a token "
            "somebody already holds; it never acquires one.",
            file=sys.stderr,
        )
        return 2

    try:
        reader = graph.GraphReader(token)
        document = migration_graph.read(
            reader,
            drive=args.drive,
            folder=args.folder,
            read_id=args.read_id,
            taken_at=args.taken_at,
            estate=args.estate,
            with_versions=args.with_versions,
            with_permissions=args.with_permissions,
        )
    except (graph.Refused, migration_graph.Unreadable) as exc:
        print(str(exc), file=sys.stderr)
        return 1

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(canonical.encode(document) + b"\n")

    carried = sorted({key for item in document["items"].values() for key in item})
    print(f"{document['estate']}")
    print(f"  read          {document['read_id']} ({document['taken_at']})")
    print(f"  items         {len(document['items'])}")
    print(f"  carried       {', '.join(carried) or 'identity only'}")
    if document.get("content_digest_algorithm"):
        print(f"  digest        {document['content_digest_algorithm']}")
    for gap in document["coverage"]:
        print(f"  not read      {gap['scope']} ({gap['state']})")
    print(f"  digest        {canonical.digest(document)}")

    # Coverage is not failure. A read that states what it could not reach is
    # doing its job; only an estate nobody could enumerate at all is an error,
    # and that raised before reaching here.
    return 0


def _cmd_migration_verify(args) -> int:
    """Two reads in, a verification record out, and refusals said out loud.

    The record is refused rather than produced when the inputs cannot support
    it — a baseline that is not earlier, or one read handed in twice. Printing
    a warning and continuing would put the operator's mistake inside a document
    that then travels as evidence.
    """
    reads = []
    # `which` is not read: the pair exists so the two sides are walked in a
    # fixed order, and the name documents which is which at the call site.
    for _which, path in (
        ("baseline", args.baseline),
        ("verification", args.verification),
    ):
        document = load_evidence(path).data
        if document.get("$schema") != migration.read_contract():
            print(
                f"{path}: not a migration read. It must declare "
                f"{migration.read_contract()}",
                file=sys.stderr,
            )
            return 2
        reads.append(document)

    move = {"kind": args.kind, "produced_by": f"m365-governance {__version__}"}
    if args.performed_by:
        move["performed_by"] = args.performed_by

    try:
        document = migration.record(baseline=reads[0], verification=reads[1], move=move)
    except migration.Unverifiable as exc:
        # A REFUSAL, AND IT EXITS AS ONE. It exited 1, the code a verification
        # that found something exits with, so a pipeline reading the code was
        # told a move had findings when no record was made at all.
        print(f"refusing to verify: {exc}", file=sys.stderr)
        return 2

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_bytes(canonical.encode(document) + b"\n")
    if args.report:
        fmt = args.report_format or (
            "html" if args.report.suffix.lower() in (".html", ".htm") else "markdown"
        )
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(migration.report(document, fmt), encoding="utf-8")

    compared = [d["name"] for d in document["dimensions"] if d["state"] == "compared"]
    skipped = [d for d in document["dimensions"] if d["state"] != "compared"]
    counts: dict[str, int] = {}
    for finding in document["findings"]:
        counts[finding["outcome"]] = counts.get(finding["outcome"], 0) + 1

    print(f"{document['baseline']['estate']}")
    print(
        f"  baseline      {document['baseline']['read_id']} "
        f"({document['baseline']['taken_at']})"
    )
    print(
        f"  verification  {document['verification']['read_id']} "
        f"({document['verification']['taken_at']})"
    )
    print(f"  compared      {', '.join(compared)}")
    for entry in skipped:
        print(f"  not compared  {entry['name']}: {entry['reason']}")
    for gap in document["baseline"]["coverage"] + document["verification"]["coverage"]:
        print(f"  not read      {gap['scope']} ({gap['state']})")
    if not document["findings"]:
        print("  nothing to report, within the coverage above")
    for outcome in ("fail", "unknown", "invalid-evidence"):
        if counts.get(outcome):
            print(f"  {outcome:<13} {counts[outcome]}")
    print(f"  digest        {migration.digest(document)}")

    # `unknown` is not a failure and does not become one here. An operator who
    # could not read half the estate has a coverage problem, not a migration
    # problem, and conflating them is what this whole contract refuses.
    return 1 if counts.get("fail") or counts.get("invalid-evidence") else 0


def _cmd_verify(args) -> int:
    """What is wrong with an assessment that arrived, or nothing.

    Deliberately its own command. Verifying is what somebody does to a document
    they received, and a check that needed the producer would only ever be
    telling them what the producer already believes.
    """
    document = load_evidence(args.assessment).data
    if "canonical" not in document:
        print(
            f"{args.assessment}: not an assessment. `verify` checks the "
            f"document `assess` writes; to re-render a report use `report`.",
            file=sys.stderr,
        )
        return 2

    problems = assessment.verify(document)
    if problems:
        for problem in problems:
            print(problem, file=sys.stderr)
        print(f"\n{args.assessment} does not verify.", file=sys.stderr)
        return 1

    manifest = document["canonical"]["manifest"]
    print(f"{manifest['assessment_id']}")
    tenant = manifest["tenant"]
    print(f"  tenant     {tenant['host']}")
    if tenant["id"]:
        print(f"  directory  {tenant['id']}")
    identity = manifest["identity"]
    print(f"  identity   {identity['summary']}: {', '.join(identity['kinds']) or '—'}")
    acquired = manifest["acquisition"]
    print(f"  acquired   {', '.join(acquired['kinds'])}")
    print(f"  created    {manifest['created_at']}")
    if manifest.get("label"):
        print(f"  label      {manifest['label']}")
    print(f"  resources  {document['canonical']['run_set']['resources']}")
    print(f"  evidence   {len(document['canonical']['evidence'])} documents")
    return 0


def _read_run_or_set(path: Path, rules_dir: Path) -> Run | RunSet:
    """A stored run, a stored run set, or an evidence document evaluated now.

    Accepting all three is not convenience. Somebody comparing two runs has a
    mix often enough: last quarter was archived as a report, this morning is a
    fresh collection, and refusing to compare them would send them to
    regenerate something they already have. A run set is the same story at
    tenant scale, where the archive is a whole estate rather than one site.
    """
    data = load_evidence(path).data
    # An assessment carries its run set inside the canonical half. Comparing
    # two of them is comparing what they concluded, and unwrapping here means
    # `diff` never learns a second shape.
    if "canonical" in data:
        return RunSet.from_dict(data["canonical"]["run_set"])
    if "runs" in data:
        return RunSet.from_dict(data)
    if "results" in data:
        return Run.from_dict(data)
    if "facts" in data:
        rules = [loaded.data for loaded in load_rules(rules_dir)]
        return evaluate(rules, data)
    raise DocumentError(
        f"{path}: neither a report (no `results` or `runs`) nor evidence (no `facts`)"
    )


def _cmd_report(args) -> int:
    data = load_evidence(args.report).data
    # An assessment is rendered from its canonical half, never from anything
    # stored under `derived`: a report that could not be regenerated from what
    # was archived would be a second original rather than a projection.
    if "canonical" in data:
        data = data["canonical"]["run_set"]
    # A run set carries `runs`; a single run carries `results`. `report` renders
    # whichever `evaluate` wrote, in whichever format is asked for now.
    if "runs" in data:
        sys.stdout.write(_render_many(RunSet.from_dict(data), args.format))
        return 0
    if "results" in data:
        sys.stdout.write(_render(Run.from_dict(data), args.format))
        return 0
    print(
        f"{args.report}: not a report. `report` re-renders a stored run or run "
        f"set; to evaluate evidence use `evaluate`.",
        file=sys.stderr,
    )
    return 2


def _cmd_diff(args) -> int:
    """What changed between two assessments.

    A COMPARISON RELATES TWO STATES AND BELONGS TO NEITHER, which is why it is
    its own document rather than a section of an assessment. It names each side
    by identity and digest and embeds neither: a comparison carrying both would
    duplicate the canonical truth it describes, and the copy is what somebody
    edits.

    It takes assessments and not runs. A run is an evaluation; an assessment is
    the thing somebody archived, and only an assessment can be named by an
    identity that verifies. Comparing what a run-level diff compares is still
    how this is computed underneath — it just is not a document anybody keeps.
    """
    documents = {}
    for side, path in (("before", args.before), ("after", args.after)):
        data = load_evidence(path).data
        if "canonical" not in data:
            print(
                f"{path}: not an assessment. `diff` compares two assessments, "
                f"which `assess` writes; a stored run is not one.",
                file=sys.stderr,
            )
            return 2
        documents[side] = data

    try:
        document = comparison.build(
            documents["before"], documents["after"], engine_version=__version__
        )
    except comparison.Incomparable as exc:
        print(f"refusing to compare: {exc}", file=sys.stderr)
        return 2

    if args.format == "json":
        sys.stdout.write(json.dumps(document, indent=2, ensure_ascii=False) + "\n")
    else:
        sys.stdout.write(reporting.comparison_to_markdown(document))

    if args.fail_on_regression:
        # A regression is leaving `pass`, and only the engine's own outcomes
        # decide that. Nothing here re-reads evidence to form a second opinion.
        left = [
            change
            for change in document["diff"]["changes"]
            if change["before"] == "pass" and change["after"] != "pass"
        ]
        if left:
            # SAY WHICH. A pipeline that stops on this exit is read from its
            # log, where the report above may be JSON nobody opens, so each
            # result that left `pass` is named on standard error and the report
            # on standard output is exactly what it would have been.
            for change in left:
                after = change["after"] or f"no result ({change['kind']})"
                print(
                    f"regressed: {change['rule']} on "
                    f"{identity.readable(change['resource'])}: "
                    f"{change['before']} -> {after}",
                    file=sys.stderr,
                )
            print(
                f"--fail-on-regression: {len(left)} result(s) left `pass`",
                file=sys.stderr,
            )
            return 1
    return 0


def _cmd_contracts(args) -> int:
    """Write the vendored bundle from THIS INSTALLATION.

    WHY A COMMAND AND NOT A DOCUMENT IN THE REPOSITORY. A consumer that had to
    clone this repository to obtain the contract could only be as current as
    whoever last remembered to copy it, and nothing could answer "is this
    bundle current?" by any automated means. The bundle now ships in the wheel,
    so `pip install` and this command are enough — and the version it declares
    is the engine's own, which moves when the engine is released.
    """
    root = packaged("generated")
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    out = args.out

    # WHAT THIS COMMAND REMOVES IS WHAT IT WROTE, AND NOTHING ELSE. It used to
    # delete `schemas/` and `csharp/` under the directory it was given before
    # writing, whatever they held, so naming a project's own root deleted two
    # of its folders. A bundle written here before is replaced, file by file,
    # as its own manifest lists them; anything else in the way is refused.
    if out.exists() and not out.is_dir():
        print(
            f"refusing to write the bundle: {out} is not a directory", file=sys.stderr
        )
        return 2
    previous = _bundle_written_in(out)
    if previous is None:
        held = [n for n in ("manifest.json", "schemas", "csharp") if (out / n).exists()]
        if held:
            print(
                f"refusing to write the bundle into {out}: {', '.join(held)} "
                "is already there and no bundle manifest says this command "
                "wrote it. Name an empty directory, or one an earlier "
                "`contracts --out` wrote.",
                file=sys.stderr,
            )
            return 2
        previous = set()

    data = packaged("schemas").parent
    copies = [(data / e["path"], out / e["path"]) for e in manifest["schemas"].values()]
    copies += [
        (model, out / "csharp" / model.name)
        for model in sorted((root / "csharp").glob("*.g.cs"))
    ]
    copies.append((root / "manifest.json", out / "manifest.json"))
    foreign = sorted(
        str(target.relative_to(out))
        for _, target in copies
        if (target.exists() or target.is_symlink()) and target not in previous
    )
    if foreign:
        print(
            f"refusing to write the bundle into {out}: {', '.join(foreign)} "
            "would be overwritten and the bundle manifest there does not list it.",
            file=sys.stderr,
        )
        return 2

    for path in previous:
        if path.is_file() or path.is_symlink():
            path.unlink()
    for sub in ("schemas", "csharp"):
        # Deepest first, and only a folder left empty: one holding anything
        # the earlier bundle did not write keeps it.
        for folder, _, _ in os.walk(out / sub, topdown=False):
            with contextlib.suppress(OSError):
                Path(folder).rmdir()

    for source, target in copies:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)

    print(
        f"contract {manifest['contract_version']} written to {out}: "
        f"{len(manifest['schemas'])} schemas, {len(manifest['generated'])} models"
    )
    return 0


def _bundle_written_in(out: Path) -> set[Path] | None:
    """The files an earlier `contracts --out` wrote in OUT, as its manifest lists them.

    `None` when OUT holds no manifest this command could have written. A
    manifest is read here, never obeyed: a path that would leave OUT, or land
    anywhere but the two folders this command writes, means the manifest is not
    one this command wrote, and nothing it names is removed.
    """
    try:
        earlier = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
        named = [e["path"] for e in earlier["schemas"].values()]
        named += [f"csharp/{model}" for model in earlier["generated"]]
        earlier["contract_version"]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    inside = out.resolve()
    files = {out / "manifest.json"}
    for name in named:
        if not isinstance(name, str):
            return None
        resolved = (out / name).resolve()
        if not resolved.is_relative_to(inside):
            return None
        if resolved.relative_to(inside).parts[:1] not in (("schemas",), ("csharp",)):
            return None
        files.add(out / name)
    return files


def _connection_row(found: sessions.Connection, active: str | None) -> dict:
    return {
        "name": found.name,
        "active": found.name == active,
        "tenant": found.tenant,
        "tenant_url": found.tenant_url,
        "tenant_id": found.tenant_id,
        "client_id": found.client_id,
        "method": found.method,
        "identity_kind": found.identity_kind,
        "identity": found.identity,
        "persisted": found.persisted,
        "logged_in_at": found.logged_in_at,
    }


def _describe_connection(row: dict) -> str:
    kept = (
        "kept in the operating system's protected storage"
        if row["persisted"]
        else "nothing kept: the certificate signs in on every run"
    )
    who = row["identity"] or "not reported by the session"
    return (
        f"{row['name']}{' (active)' if row['active'] else ''}\n"
        f"  tenant      {row['tenant']}  ({row['tenant_url']})\n"
        f"  directory   {row['tenant_id'] or 'not established'}\n"
        f"  application {row['client_id']}\n"
        f"  signs in as {row['identity_kind']}, by {row['method']}; who: {who}\n"
        f"  session     {kept}\n"
        f"  recorded    {row['logged_in_at']}\n"
    )


def _cmd_login(args) -> int:
    """Sign in once, and keep the session because the operator asked.

    THE ONLY COMMAND THAT KEEPS ONE. Everything else authenticates for itself
    and leaves nothing behind, unless a session this command stored is there
    to be used. Three refusals come before any sign-in: an identity that is
    ambiguous, a machine that cannot run the collector, and storage that would
    not protect the token. One check comes after it, because what was believed
    about storage beforehand is not what is on disk afterwards.
    """
    _project(args)
    if not args.site_url and not args.tenant_url:
        print(
            "login needs --tenant-url or --site-url: a tenant to sign in to. "
            f"For example:\n  {COMMAND} login --client-id ID "
            "--tenant-url https://TENANT-admin.sharepoint.com",
            file=sys.stderr,
        )
        return 2
    try:
        _authentication(args)
    except AmbiguousIdentity as refusal:
        print(f"refusing to run: {refusal}", file=sys.stderr)
        return 2
    for problem in collecting.preflight():
        print(problem, file=sys.stderr)
        return 2

    delegated = not args.certificate_path
    where = sessions.storage()
    if delegated and not where.protected and not args.dry_run:
        print(
            f"refusing to keep a session: {where.detail}. A sign-in kept here "
            f"would be written to an unprotected file. Run commands without "
            f"`login` (each signs in for itself), or use a certificate.",
            file=sys.stderr,
        )
        return 2

    def report(line: str) -> None:
        if args.format != "text":
            return
        shown = connecting.readable(line)
        if shown is not None:
            UI.progress(shown)

    established = connecting.connect(
        client_id=args.client_id,
        site_url=args.site_url,
        tenant_url=args.tenant_url,
        device_login=args.device_login,
        dry_run=args.dry_run,
        certificate_path=str(args.certificate_path) if args.certificate_path else None,
        tenant_id=args.tenant_id,
        certificate_password_env=args.certificate_password_env,
        persist_login=delegated,
        on_progress=None if args.dry_run else report,
    )
    if args.dry_run:
        print(established.output[0])
        return 0

    address = args.tenant_url or args.site_url
    if established.reach is not connecting.Reach.ESTABLISHED:
        # NOTHING IS RECORDED. A connection that did not open is not a
        # connection, and a record of one would be used by the next command.
        # AND THE LIBRARY IS TOLD TO KEEP NOTHING. It records the decision to
        # keep sign-ins before anybody signs in, so a login that was cancelled
        # or refused would otherwise leave the next ordinary sign-in for this
        # tenant to be kept without anybody asking. Found on the first live
        # attempt, which was cancelled.
        if delegated:
            sessions.forget_registration(address, args.client_id)
        if args.format == "json":
            print(
                json.dumps(
                    {
                        "logged_in": False,
                        "connection": connecting.document(established),
                    },
                    indent=2,
                )
            )
        else:
            print()
            sys.stdout.write(connecting.describe(established))
            print("Not logged in: no session was established, so nothing was kept.")
        return 1

    exposed = sessions.readable_token_cache() if delegated else None
    if exposed is not None:
        cleared, _why = connecting.logout(
            client_id=args.client_id, tenant_url=address, device_login=args.device_login
        )
        print(
            f"refusing to keep this session: the sign-in was written to {exposed} "
            f"in plain text. "
            + (
                "It has been removed."
                if cleared
                else f"It could NOT be removed: delete {exposed}."
            ),
            file=sys.stderr,
        )
        return 1

    store = sessions.load()
    record = sessions.Connection(
        name=args.name or sessions.default_name(address),
        tenant_url=address,
        client_id=args.client_id,
        method=established.method,
        persisted=delegated,
        logged_in_at=established.attempted_at,
        identity_kind=established.identity,
        identity=None,
        tenant_id=established.observed_tenant_id
        or established.resolved_tenant_id
        or args.tenant_id,
        certificate_path=str(args.certificate_path) if args.certificate_path else None,
        certificate_password_env=args.certificate_password_env,
    )
    replaced = store.add(record)
    store.save()
    row = _connection_row(record, store.active)
    if args.format == "json":
        print(
            json.dumps(
                {
                    "logged_in": True,
                    "replaced": replaced,
                    "storage": where.detail if delegated else None,
                    "record": row,
                    "connection": connecting.document(established),
                },
                indent=2,
            )
        )
        return 0
    print()
    sys.stdout.write(connecting.describe(established))
    print()
    print(f"Logged in. Later commands for {record.tenant} use this connection.")
    sys.stdout.write(_describe_connection(row))
    if delegated:
        print(f"  stored in   {where.detail}")
    for name in replaced:
        print(
            f"  replaced    {name}: one identity per tenant and "
            f"application registration"
        )
    print(f"`{COMMAND} logout` removes it.")
    return 0


def _unrecorded(store: sessions.Store) -> list[str]:
    """Sign-ins the library is set to keep that no connection here accounts for."""
    known = {(c.tenant, c.client_id.lower()) for c in store.connections if c.persisted}
    return sorted(
        {
            tenant
            for tenant, client in sessions.kept_registrations()
            if (tenant, client) not in known
        }
    )


def _cmd_status(args) -> int:
    """Which connection later commands will use. Reaches no tenant."""
    try:
        store = sessions.load()
    except sessions.SessionError as problem:
        print(str(problem), file=sys.stderr)
        return 2
    current = store.current()
    unrecorded = _unrecorded(store)
    for tenant in unrecorded if args.format != "json" else []:
        print(
            f"note: the sign-in library is set to keep sign-ins for {tenant}, and no "
            f"connection here records one. `{COMMAND} login` for that tenant records "
            f"it; `{COMMAND} logout` then removes it.",
            file=sys.stderr,
        )
    if args.format == "json":
        print(
            json.dumps(
                {
                    "unrecorded": unrecorded,
                    "logged_in": current is not None,
                    "active": _connection_row(current, store.active)
                    if current
                    else None,
                    "stored": len(store.connections),
                    "verified_now": False,
                },
                indent=2,
            )
        )
        return 0 if current else 1
    if current is None:
        stored = len(store.connections)
        print(
            "Logged out: no active connection."
            + (
                f" {stored} stored; `{COMMAND} connection use NAME` selects one."
                if stored
                else f" `{COMMAND} login` keeps one; without it every command "
                f"signs in for itself."
            )
        )
        return 1
    sys.stdout.write(_describe_connection(_connection_row(current, store.active)))
    print(
        f"This is the local record, not a check: `{COMMAND} connect` asks the tenant "
        f"whether the session still signs in and what it may read."
    )
    return 0


def _remove_connection(store: sessions.Store, found: sessions.Connection) -> bool:
    """Clear what was persisted for one connection, then drop its record."""
    if found.persisted:
        for problem in collecting.preflight():
            print(problem, file=sys.stderr)
            return False

        def report(line: str) -> None:
            shown = connecting.readable(line)
            if shown is not None:
                UI.progress(shown)

        cleared, why = connecting.logout(
            client_id=found.client_id,
            tenant_url=found.tenant_url,
            device_login=found.method == "device-code",
            on_progress=report,
        )
        if not cleared:
            # THE RECORD STAYS. Dropping it would report a logout while the
            # token is still in storage, usable by anything that signs in for
            # this tenant and application registration.
            print(
                f"{found.name}: the stored sign-in was NOT removed ({'; '.join(why)}). "
                f"The record is kept so this is not mistaken for a logout.",
                file=sys.stderr,
            )
            return False
    store.remove(found.name)
    store.save()
    print(
        f"{found.name}: logged out"
        + (
            ", stored sign-in removed."
            if found.persisted
            else "; a certificate keeps no session, the record is removed."
        )
    )
    return True


def _cmd_logout(args) -> int:
    try:
        store = sessions.load()
    except sessions.SessionError as problem:
        print(str(problem), file=sys.stderr)
        return 2
    if args.all and args.name:
        print("logout takes --name or --all, not both.", file=sys.stderr)
        return 2
    if args.all:
        targets = list(store.connections)
    else:
        found = store.get(args.name) if args.name else store.current()
        if found is None:
            print(
                f"no connection named {args.name}."
                if args.name
                else "Already logged out: no active connection.",
                file=sys.stderr if args.name else sys.stdout,
            )
            return 2 if args.name else 0
        targets = [found]
    done = [_remove_connection(store, found) for found in targets]
    return 0 if all(done) else 1


def _cmd_connection(args) -> int:
    try:
        store = sessions.load()
    except sessions.SessionError as problem:
        print(str(problem), file=sys.stderr)
        return 2
    if args.connection_command == "list":
        rows = [_connection_row(c, store.active) for c in store.connections]
        if args.format == "json":
            print(json.dumps(rows, indent=2))
        elif not rows:
            print(f"No stored connections. `{COMMAND} login` keeps one.")
        else:
            for row in rows:
                sys.stdout.write(_describe_connection(row))
        return 0
    try:
        if args.connection_command == "use":
            chosen = store.use(args.name)
            store.save()
            print(f"{chosen.name} is the active connection, for {chosen.tenant}.")
            return 0
        found = store.get(args.name)
        if found is None:
            raise sessions.SessionError(f"no connection named {args.name}")
    except sessions.SessionError as problem:
        print(
            f"{problem}. `{COMMAND} connection list` shows what is stored.",
            file=sys.stderr,
        )
        return 2
    return 0 if _remove_connection(store, found) else 1


def _read_help(given: list[str]) -> str | None:
    """Help for a grouped read, when that is what was asked for.

    `m365g spo owner list --help` is answered here rather than by the flat
    command's parser, because what a person needs before reading is not a list
    of sixteen collections: it is what THIS one reads, what it needs to be
    allowed to, and which rules use it. All of it comes from the capability
    manifest, which is derived from the collectors themselves.
    """
    if not given or given[0] not in grouping.BY_NAME:
        return None
    if not {"-h", "--help"} & set(given):
        return None
    group = grouping.BY_NAME[given[0]]
    words = [word for word in given[1:] if word not in ("-h", "--help")]
    for path, flat in group.paths.items():
        if (
            tuple(words[: len(path)]) == path
            and flat[0] == "collect"
            and len(flat) == 2
        ):
            break
    else:
        return None
    chosen = collecting.SLICES[flat[1]]
    entry = next(
        (
            c
            for c in capabilities.manifest(None)["capabilities"]
            if c["name"] == flat[1]
        ),
        {},
    )
    collector = entry.get("collector", {})
    # PER KIND OF SIGN-IN, as `collector describe` prints it. One `Permissions`
    # line described two identities, and was right for one of them at best.
    held = collector.get("access") or access.published(flat[1])
    person, application = held["delegated"], held["application"]
    name = f"{_invoked_as()} {group.name} {' '.join(path)}"
    address = "--site-url SITE" if chosen.needs_site else ""
    if chosen.needs_tenant:
        address = f"{address} --tenant-url ADMIN".strip()
    example = f"{name} {address}".strip()
    rules = ", ".join(entry.get("consumed_by") or []) or "none yet"
    if chosen.source == "graph":
        signs_in = (
            "as the active connection (`login`) for the scope beside Person, or "
            "with a certificate, or with a token the operator supplies"
        )
    elif chosen.collector.name == collecting.COLLECTOR.name:
        signs_in = "as the active connection (`login`), or with --client-id"
    else:
        signs_in = (
            "for itself on every delegated run: a kept session is not reused "
            "by this read"
        )
    return "\n".join(
        [
            f"{name}",
            f"  {chosen.describes}.",
            "",
            f"  Reads        {', '.join(collector.get('reads') or ['not recorded'])}",
            f"  Person       {access.summary(person)}",
            f"               through {person['signs_in_through']}",
            f"  Application  {access.summary(application)}",
            f"  Needs        {address or 'no address beyond the connection'}",
            f"  Signs in     {signs_in}",
            f"  Feeds rules  {rules}",
            f"  Proved live  {collector.get('live_validation_state', 'not recorded')}",
            "",
            "Examples",
            f"  {example}",
            f"  {example} --output csv",
            f"  {example} --evidence-out ./evidence",
            "",
            "What is printed is a view. --evidence-out keeps the evidence, which",
            "is what rules evaluate. `not-established` beside Person or",
            "Application means no source has settled what that sign-in needs",
            "for this read, not that it needs nothing.",
            "",
            f"Every option: {_invoked_as()} collect {flat[1]} --help",
            "(the same command)",
            "",
            DOCS,
        ]
    )


#: What to do about a sign-in that was refused, by the reason this engine gives it.
_NEXT_STEP = {
    connecting.Reason.CONSENT_REQUIRED: "An administrator has to consent to the "
    "application's permissions in Microsoft Entra; then run this again.",
    connecting.Reason.APPLICATION_NOT_IN_DIRECTORY: "--client-id names an "
    "application this directory does not have. Use the id of an app "
    "registration in the tenant being read.",
    connecting.Reason.DIRECTORY_NOT_FOUND: "The directory was not found. Check "
    "the tenant address or --tenant-id.",
    connecting.Reason.BLOCKED_BY_POLICY: "A sign-in policy refused this "
    "sign-in (Conditional Access, or Security Defaults). The sign-in log in "
    "Microsoft Entra names the policy.",
    connecting.Reason.CERTIFICATE_REJECTED: "The certificate was not accepted. "
    "Check that its public key is on the app registration and that the "
    "password variable holds the right password.",
    connecting.Reason.ADDRESS_NOT_RESOLVED: "The address did not resolve. Check "
    "the tenant name in the URL.",
}

_NOT_PERMITTED = re.compile(
    r"access.{0,3}denied|\b403\b|forbidden|unauthorized|insufficient privileges"
    r"|not have permission|Authorization_RequestDenied",
    re.IGNORECASE,
)


def _explain_failure(outcome) -> None:
    """Say why a collection failed, where this engine can tell, and what to do.

    AUTHENTICATION AND AUTHORIZATION ARE KEPT APART HERE TOO. An identity that
    could not sign in and one that signed in and was not allowed to read send
    a person to different places, and one message for both sends them to the
    wrong one half the time. Where the cause is not recognised nothing is
    guessed: the collector's own last words are shown as they arrived.
    """
    text = "\n".join(part for part in (outcome.stderr, outcome.stdout) if part)
    lines = [
        connecting.ANSI.sub("", line) for line in text.splitlines() if line.strip()
    ]
    # Only the directory's own error codes classify here. Whether the address
    # resolved is not this function's question: a collection got further than
    # that, so the absence of a code is `not classified` and never an address.
    reason = connecting._reason(
        connecting.Reach.REFUSED, {"resolved_tenant_id": "not-asked"}, lines
    )
    if reason in _NEXT_STEP:
        print(f"  why: the sign-in was refused ({reason}).", file=sys.stderr)
        print(f"  next: {_NEXT_STEP[reason]}", file=sys.stderr)
    elif _NOT_PERMITTED.search(text):
        print(
            "  why: the identity signed in and was NOT permitted to read this. "
            "That is authorization, not authentication.",
            file=sys.stderr,
        )
        print(
            f"  next: `{COMMAND} connect` says what this identity may read; "
            f"--help on the grouped command names the permissions it needs.",
            file=sys.stderr,
        )
    elif lines:
        print(f"  the collector's last words: {lines[-1][:300]}", file=sys.stderr)


def _what_can_be_read() -> str:
    """Every read, by group, for somebody who asked to collect and not what."""
    lines = ["Say what to read. Each of these reads one thing:", ""]
    for group in grouping.GROUPS:
        reads = [
            (path, flat[1])
            for path, flat in group.paths.items()
            if flat[0] == "collect" and len(flat) == 2
        ]
        for path, name in reads:
            command = f"{_invoked_as()} {group.name} {' '.join(path)}"
            lines.append(f"  {command.ljust(36)}  {collecting.SLICES[name].describes}")
    lines += ["", "Add --help to any of them for what it needs.", "", DOCS]
    return "\n".join(lines)


def _cmd_group(args) -> int:
    """Say what a group contains. Reaches nothing and decides nothing."""
    group = grouping.BY_NAME[args.command]
    parser = _build_parser()
    action = next(
        a for a in parser._actions if isinstance(a, argparse._SubParsersAction)
    )
    said = {choice.dest: choice.help or "" for choice in action._choices_actions}

    def describe(flat: tuple[str, ...]) -> str:
        if flat[0] == "collect" and len(flat) == 2:
            return collecting.SLICES[flat[1]].describes
        return said.get(flat[0], "")

    text = grouping.listing(group, _invoked_as(), describe)
    asked = list(args.rest)
    if not asked:
        print(f"{text}\n\n{DOCS}")
        return 0
    print(
        f"{_invoked_as()} {group.name} has no `{' '.join(asked)}`.\n\n{text}",
        file=sys.stderr,
    )
    return 2


_COMMANDS = {
    "list-rules": _cmd_list_rules,
    "show-rule": _cmd_show_rule,
    "capabilities": _cmd_capabilities,
    "collect": _cmd_collect,
    "connect": _cmd_connect,
    "run": _cmd_run,
    "setup": _cmd_setup,
    "explain": _cmd_explain,
    "doctor": _cmd_doctor,
    "stats": _cmd_stats,
    "validate": _cmd_validate,
    "evaluate": _cmd_evaluate,
    "assess": _cmd_assess,
    "verify": _cmd_verify,
    "migration-read": _cmd_migration_read,
    "migration-verify": _cmd_migration_verify,
    "report": _cmd_report,
    "diff": _cmd_diff,
    "inspect": _cmd_inspect,
    "inspect-diff": _cmd_inspect_diff,
    "exceptions": _cmd_exceptions,
    "collector": _cmd_collector,
    "contracts": _cmd_contracts,
    "login": _cmd_login,
    "status": _cmd_status,
    "logout": _cmd_logout,
    "connection": _cmd_connection,
    **{group.name: _cmd_group for group in grouping.GROUPS},
}


def _readable_output() -> None:
    """Say what this engine says on a console that is not UTF-8.

    THE READER OF THIS PRODUCT IS MOSTLY ON WINDOWS, where Python encodes
    stdout with the ANSI code page unless something says otherwise. This engine
    writes an em dash beside every detail, a middot between fields and an arrow
    between two outcomes in a comparison. `cp1252` has the first two and not the
    arrow, so `compare` did not print a wrong character on a Windows console: it
    raised `UnicodeEncodeError` and exited `1` - the code reserved for a
    governance result that came back negative, on a run that produced a result
    and then failed to say it.

    Found by the journey job on a Windows runner, which crashed printing its own
    green tick. That is the whole argument for running the artefact on the
    reader's operating system rather than on the author's.

    `replace` rather than `strict`: a console that cannot draw an arrow should
    show a question mark and the answer, never a traceback instead of both.
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            reconfigure(encoding="utf-8", errors="replace")


#: THE ENGINE'S ONE VOICE. Created here rather than passed down, because a
#: parameter threaded through forty commands is a parameter somebody forgets,
#: and the forgotten one writes to stdout. Tests substitute the streams.
UI = presentation.Presentation()


#: What `--output` may say as a format, across the commands.
_OUTPUT_WORDS = {"text", "json", "csv", "md", "markdown", "html"}


def _format_option(parser: argparse.ArgumentParser, argv: list[str]):
    """The command's `--format` option and whether it takes a directory too."""
    subs = argparse._SubParsersAction
    action = next(a for a in parser._actions if isinstance(a, subs))
    sub = action.choices.get(argv[0])
    if sub is None:
        return None, False
    if argv[0] == "connection" and len(argv) > 1:
        nested = next((a for a in sub._actions if isinstance(a, subs)), None)
        sub = (nested.choices.get(argv[1]) if nested else None) or sub
    fmt = next((a for a in sub._actions if "--format" in a.option_strings), None)
    directory = any("--output" in a.option_strings for a in sub._actions)
    return fmt, directory


def _uniform_output(parser: argparse.ArgumentParser, argv: list[str]) -> list[str]:
    """Let `--output FORMAT` mean the same thing on every command.

    Commands that already chose a format with `--format` keep it; `--output`
    is the same option under the name every command shares, and `md` is
    `markdown` where that is what the command calls it. On `run`, `--output`
    was always the evidence directory: a format word is read as a format, any
    other value is still the directory, and `--evidence-out` is its new name.
    `collect` reads both spellings itself.
    """
    if not argv or argv[0] == "collect":
        return argv
    fmt, has_directory = _format_option(parser, argv)
    if fmt is None and not has_directory:
        return argv
    said_format = any(w == "--format" or w.startswith("--format=") for w in argv)
    out: list[str] = []
    index = 0
    while index < len(argv):
        word = argv[index]
        name, _, attached = word.partition("=")
        joined = "=" in word
        value = attached if joined else None
        if not joined and index + 1 < len(argv):
            value = argv[index + 1]
        step = 1 if joined else 2
        if name == "--evidence-out" and has_directory and value is not None:
            out += ["--output", value]
            index += step
            continue
        as_format = value in _OUTPUT_WORDS or not has_directory
        if name == "--output" and fmt is not None and value is not None and as_format:
            if said_format:
                raise _Refused(
                    f"{argv[0]} was given a format twice: --format and "
                    f"--output {value}. They are one option; pass one."
                )
            choices = {str(c) for c in (fmt.choices or [])}
            if value == "md" and "markdown" in choices:
                value = "markdown"
            out += ["--format", value]
            index += step
            continue
        out.append(word)
        index += 1
    return out


def main(argv: list[str] | None = None) -> int:
    _readable_output()
    # A grouped path is the flat command by another name (grouping.py).
    given = list(sys.argv[1:] if argv is None else argv)
    read_help = _read_help(given)
    if read_help is not None:
        print(read_help)
        return 0
    parser = _build_parser()
    if not given:
        # Nothing was asked. The overview is the answer, not a usage error.
        parser.print_help()
        return 0
    flat = grouping.regroup(given)
    if flat[:1] == ["collect"] and (len(flat) == 1 or flat[1].startswith("-")):
        if {"-h", "--help"} & set(flat):
            # ASKED FOR HELP, AND ANSWERED WITH IT. `collect --help` exited 0
            # in every earlier version and a script that checks for it kept
            # working; the list of reads is the help, on stdout, and asking
            # for it is not a mistake.
            print(_what_can_be_read())
            return 0
        print(_what_can_be_read(), file=sys.stderr)
        return 2
    named = grouping.grouped_name(given)
    if named is not None:
        # A mistake made under a grouped name is reported under that name. A
        # read was left out, so `spo site list --period D1` was reported as an
        # error of `m365g [--version] COMMAND ... collect`.
        subs = argparse._SubParsersAction
        action = next(a for a in parser._actions if isinstance(a, subs))
        target = action.choices[flat[0]]
        target.prog = f"{_invoked_as()} {' '.join(named)}"
        if flat[0] == "collect":
            # The read's name already says which collection: a usage line
            # asking for SLICE again could not be pasted back.
            target.usage = "%(prog)s [options]"
    try:
        given = _uniform_output(parser, grouping.regroup(given))
    except _Refused as refusal:
        print(f"{refusal}", file=sys.stderr)
        return 2
    args = parser.parse_args(given)
    try:
        return _COMMANDS[args.command](args)
    except DuplicateResource as exc:
        # Two documents about one resource. One sentence, not a traceback: the
        # engine is refusing to average two answers, and the caller needs to
        # know which resource, not where in the code it was caught.
        print(f"{exc}", file=sys.stderr)
        return 2
    except DocumentError as exc:
        print(f"document error: {exc}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as exc:
        print(f"not valid JSON: {exc}", file=sys.stderr)
        return 2
    except ProfileNotFound as exc:
        print(f"{exc}".strip("\n"), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
