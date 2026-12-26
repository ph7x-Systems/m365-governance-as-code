"""One command from a configured target to a report.

WHY THIS EXISTS. A tenant assessed end to end was ten `collect` commands and
then an `evaluate`, and the person running them had to know what a slice is
before they could obtain a first result. Choosing among ten slices is a
decision this product is able to make from the target it was given, and asking
somebody to make it before they have seen a single finding is asking them to
learn the architecture in order to use the tool.

WHAT IT DOES NOT DO. It does not decide anything a rule decides, it does not
merge evidence, and it does not make a slice apply to a target it does not
apply to. It plans, runs what it planned, and says what it did not run.

**A SLICE THAT WAS NOT ATTEMPTED IS REPORTED, NEVER DROPPED.** This is the
engine's own rule arriving one layer earlier: missing evidence is a fact about
collection, and a run that quietly skipped half its slices would produce a
report that looks complete to the only person who could tell that it is not.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from . import access
from .collecting import SLICES, Slice, application_problem, organization_problem


class Planned(StrEnum):
    """Whether a slice will be attempted, and if not, why not."""

    ATTEMPT = "attempt"
    """The target carries what this slice needs."""

    NO_SITE = "no-site"
    """It reads one site and no site address was configured."""

    NO_TENANT = "no-tenant"
    """It reads the organisation and no admin address was configured."""

    NO_TOKEN = "no-token"
    """It reads Microsoft Graph and the run holds no token and no certificate."""

    NO_POWERSHELL = "no-powershell"
    """It runs through PowerShell and this machine has none."""

    NO_ORGANIZATION = "no-organization"
    """It signs in to Exchange Online as an application, and the tenant id is
    not the organisation's primary .onmicrosoft.com domain."""

    NO_APPLICATION_SIGN_IN = "no-application-sign-in"
    """The run signs in as the application from a certificate file, and this
    collector cannot take one: without it, it would sign a person in."""

    NOT_NEEDED = "not-needed"
    """No selected rule reads what it produces."""

    LEFT_OUT = "left-out"
    """The caller named the collections to attempt, and this is not one."""


#: Why each refusal, in words a person can act on. Written here rather than
#: at the point of printing, so that the plan and the report of the run cannot
#: describe the same decision differently.
BECAUSE: dict[Planned, str] = {
    Planned.NO_SITE: "reads one site, and no site address is configured",
    Planned.NO_TENANT: "reads the organisation, and no admin address is configured",
    # WHAT IS TRUE OF A RUN, NOT OF THE ENGINE. This said the engine never
    # acquires a token, while the same run mints one from the registration's
    # certificate and `collect` signs in as a person: a reader was told a
    # capability did not exist at the moment it could have used it.
    Planned.NO_TOKEN: (
        "reads Microsoft Graph, and this run has no token for it: set "
        "M365_GOVERNANCE_GRAPH_TOKEN, or give the registration's certificate "
        "(--client-id, --tenant-id, --certificate-path) so one is minted"
    ),
    Planned.NO_POWERSHELL: (
        "runs through PowerShell 7, and this machine has none: `doctor` "
        "gives the command for this system"
    ),
    Planned.NO_ORGANIZATION: (
        "signs in to Exchange Online as an application, which names the "
        "organisation by its primary .onmicrosoft.com domain, and --tenant-id "
        "is not one: pass that domain, which every other collection accepts too"
    ),
    Planned.NO_APPLICATION_SIGN_IN: (
        "cannot sign in as the application from --certificate-path, and would "
        "sign a person in instead: collect it on its own without a certificate"
    ),
    Planned.NOT_NEEDED: (
        "produces nothing any selected rule reads, and a run does not read a "
        "tenant for a question nobody asked"
    ),
    Planned.LEFT_OUT: ("left out by --only"),
}


@dataclass(frozen=True)
class Step:
    """One slice, and what is going to happen to it."""

    slice: Slice
    planned: Planned

    @property
    def name(self) -> str:
        return self.slice.name

    @property
    def because(self) -> str:
        return BECAUSE.get(self.planned, "")


def plan(
    *,
    site_url: str | None,
    tenant_url: str | None,
    has_graph_token: bool,
    has_powershell: bool = True,
    needed: set[str] | None = None,
    only: set[str] | None = None,
    tenant_id: str | None = None,
    certificate: bool = False,
) -> list[Step]:
    """Every slice this engine holds, and whether the target reaches it.

    EVERY SLICE, NOT THE ONES THAT APPLY. The list is the whole catalogue with
    a verdict against each, because the value of the unattempted ones is
    exactly that somebody reads them: a target with no admin address cannot see
    the organisation's own sharing settings, and that is a fact about the run
    which no report over the collected evidence could recover.

    Ordered by name so that two runs of one version plan identically.
    """
    steps = []
    for name in sorted(SLICES):
        chosen = SLICES[name]
        # WHAT THE SELECTION NEEDS, AND NOTHING ELSE.
        #
        # A profile naming one Entra rule read the whole tenant -- SharePoint
        # sites, Exchange forwarding, licensing -- because the plan was built
        # from the TARGET and the profile was applied afterwards, at evaluation.
        # So somebody asking one question authorised one read and got seven, and
        # a consumer showing them the acquisition plan for their selection was
        # showing them something smaller than what would actually happen.
        #
        # A larger read than the question needs is not a performance problem. It
        # is a request against somebody's directory that they did not make.
        if only is not None and name not in only:
            # THE CALLER'S OWN LIMIT, AND IT IS SHOWN. A collection left out is
            # listed as left out, never dropped from the plan: what a run did
            # not read is part of what its report means.
            steps.append(Step(slice=chosen, planned=Planned.LEFT_OUT))
            continue
        if needed is not None and name not in needed:
            steps.append(Step(slice=chosen, planned=Planned.NOT_NEEDED))
            continue
        if chosen.source == "graph" and not has_graph_token:
            planned = Planned.NO_TOKEN
        elif chosen.source == "powershell" and not has_powershell:
            # A PLAN THAT PROMISES WHAT THE MACHINE CANNOT DO IS THE DEFECT THIS
            # WHOLE COMMAND EXISTS TO AVOID. Observed on a clean machine,
            # 2026-08-20: with no PowerShell installed, `run --dry-run` printed
            # "Plan: 2 of 11 collections" and exited 0 — and a dry run is
            # precisely what somebody uses to find out whether they are ready.
            # The Graph slice already said its token was missing; the ten that
            # need an interpreter said nothing about it, and the engine knew.
            planned = Planned.NO_POWERSHELL
        elif organization_problem(chosen, tenant_id, certificate):
            # Refused in the plan, so that the plan and the run say the same
            # thing: the run attempts only what the plan attempts.
            planned = Planned.NO_ORGANIZATION
        elif application_problem(chosen, certificate):
            # A run that names the application's certificate never signs a
            # person in, so a collector that would is not attempted in it.
            planned = Planned.NO_APPLICATION_SIGN_IN
        elif chosen.needs_site and not site_url:
            planned = Planned.NO_SITE
        elif chosen.needs_tenant and not tenant_url:
            planned = Planned.NO_TENANT
        else:
            planned = Planned.ATTEMPT
        steps.append(Step(slice=chosen, planned=planned))
    return steps


def attempted(steps: list[Step]) -> list[Step]:
    return [step for step in steps if step.planned is Planned.ATTEMPT]


def signing_in(step: Step, *, certificate: bool, token: bool) -> tuple[str, ...]:
    """Which kinds of sign-in one step can make in this run.

    A PowerShell collection signs in as the application when a certificate is
    given, and signs a person in otherwise, `licensing` included, which reads
    Microsoft Graph through its own PowerShell module. A collection the engine
    reads from Microsoft Graph itself never signs a person in during a run: its
    token is the one handed in through the environment, spent first and either
    kind, because the engine did not mint it and cannot say whose it is, or one
    minted from the certificate, as the application. With neither, the plan
    does not attempt it."""
    if step.slice.source == "graph":
        return access.KINDS if token else ("application",)
    return ("application",) if certificate else ("delegated",)


#: How each kind reads in the plan.
AS = {"delegated": "as a person", "application": "as the application"}


def describe(
    steps: list[Step], *, certificate: bool = False, token: bool = False
) -> str:
    """The plan, for a person, before anything reaches a tenant."""
    doing = attempted(steps)
    # The widest name sets the column. A fixed sixteen ran `conditional-access`,
    # `service-principals` and `tenant-governance` into the words beside them.
    width = max((len(step.name) for step in steps), default=0)
    lines = [f"Plan: {len(doing)} of {len(steps)} collections", ""]
    for step in doing:
        lines.append(f"  run      {step.name:{width}} {step.slice.describes}")
    if doing:
        # WHAT THE PERSON APPROVING THE PLAN IS ABOUT TO EXERCISE, FOR THE
        # SIGN-IN THIS RUN MAKES. One list per collection described two
        # identities, and a person signing in and an application holding a
        # certificate need different things for the same reads. Read from the
        # access record the capability manifest publishes, so the permission
        # is never typed a second time.
        either = any(
            len(signing_in(step, certificate=certificate, token=token)) > 1
            for step in doing
        )
        lines += [
            "",
            "  Permissions each one needs for the sign-in this run makes, as "
            "recorded for it",
            "  (`collector describe NAME`). A person signs in unless a "
            "certificate is given,",
            "  except for a collection the engine reads from Microsoft Graph "
            "itself: a run",
            "  reads those with the token in the environment or as the application.",
            *(
                [
                    "  A token in the environment can be either kind, so both "
                    "are shown for it."
                ]
                if either
                else []
            ),
            "  `not-established` is a need no source has settled, never one that "
            "is not there.",
            "  The plan reads no grant: `connect` asks the tenant what this "
            "identity may read.",
        ]
        for step in doing:
            for kind in signing_in(step, certificate=certificate, token=token):
                needs = access.summary(access.cell(step.name, kind))
                lines.append(f"  needs    {step.name:{width}} {AS[kind]}: {needs}")
    skipped = [s for s in steps if s.planned is not Planned.ATTEMPT]
    if skipped:
        lines.append("")
        for step in skipped:
            lines.append(f"  not run  {step.name:{width}} {step.because}")
        lines += [
            "",
            "  A collection that was not attempted is not a resource that is not",
            "  there. Nothing below reads these, and no rule over the evidence",
            "  can recover what they would have said.",
        ]
    return "\n".join(lines) + "\n"
