"""Running a collector, and nothing else.

`collect` reads a tenant and writes evidence. It never evaluates a rule, and
the separation is deliberate rather than tidy: a command that collected and
judged in one step would produce a conclusion nobody could reproduce without
the tenant in front of them.

The evidence is a file. Anybody can read it, keep it, send it to somebody who
has no access, and evaluate it a year later against a different rule set. That
is the whole reason the two halves are separate.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from . import canonical, registry
from .resources import packaged

#: The manifest a collection writes beside its evidence, and the pattern a
#: consumer globs for.
#:
#: ONE FILE PER COLLECTION AND NEVER OVERWRITTEN. The documented layout gives
#: each slice its own directory, so the plain name is the ordinary case. It is
#: not enforced, and two collections pointed at one directory used to be
#: possible; the second would have replaced the first's account of itself with
#: no diagnostic, destroying the only record that the earlier one was partial.
#: A second collection in the same directory therefore carries its own short
#: identity in the filename instead.
MANIFEST = "collection-manifest.json"
MANIFEST_GLOB = "collection-manifest*.json"

#: What the manifest's digest is taken over: everything except the identity it
#: produces and the digest block that holds it. Naming them in the document
#: means a consumer verifying one does not have to know which engine wrote it.
DIGESTED = (
    "$schema",
    "acquisition",
    "artefacts",
    "because",
    "coverage",
    "exit_code",
    "finished_at",
    "identity",
    "observed",
    "requested",
    "seconds",
    "slice",
    "started_at",
    "state",
    "versions",
)

# Asked of the import system, not derived from this file's position. The
# previous form was `Path(__file__).resolve().parents[2] / "collectors" / ...`,
# which is right from `src/m365_governance/` and points at
# `lib/python3.x/collectors` from site-packages: plausible, anchored to
# `__file__` rather than to the working directory, and absent.
COLLECTOR = packaged("collectors") / "powershell" / "sharepoint" / "Get-SpoEvidence.ps1"


class Live(StrEnum):
    """What a run against a real tenant has established about ONE slice.

    THIS WAS A SENTENCE, AND A SENTENCE CANNOT BE DERIVED FROM. Five slices
    carried five different strings -- `live-validated`, `fully live-validated`,
    `negative path validated`, `provider live-validated, slice not
    live-validated` -- and the schema typed the field as any non-empty string.
    Anything that wanted to know whether a question can be answered from a real
    tenant had to interpret prose, which means a second table mapping phrases
    to meanings, kept by hand, diverging the first time somebody rephrased one.

    Four states, and the difference between them is what was OBSERVED:

    `none`          offline tests only. The collector behaves as somebody
                    believed the API behaves. No rule should rest on it.
    `negative_only` it ran against a real tenant and the surface was absent or
                    empty. That the collector reports nothing correctly is
                    proved; that it reports something correctly is not.
    `provider_only` the transport underneath it read a real tenant, this
                    slice's own path did not.
    `partial`       this slice's own path read a real tenant for SOME of the
                    areas it covers, and never ran for the others.
    `full`          the path that produces this slice's evidence was observed
                    against a real tenant.

    THE FIFTH STATE ARRIVED BECAUSE THE FOURTH WAS A LIE. Licensing reads four
    independent coverage areas; two were observed against a real directory and
    two have never run. `full` claims a path that was not taken and
    `provider_only` says this slice's own path read nothing, which is false: it
    read two of its four. There was no honest value, so the slice would have
    shipped carrying a wrong one — and a wrong state is worse than a coarse
    one, because everything downstream derives from it rather than from the
    sentence beside it.

    The sentence is still published, and it is now RENDERED from the state, so
    the two cannot disagree.
    """

    NONE = "not live-validated"
    NEGATIVE_ONLY = "negative path validated"
    PROVIDER_ONLY = "provider live-validated, slice not live-validated"
    PARTIAL = "partially live-validated"
    FULL = "live-validated"


#: Where a comparison against a second authoritative surface stands. The last
#: three are not interchangeable, and the difference between them is the point:
#: `none-exists` is a finding about the vendor's surfaces,
#: `not-observable-with-current-authority` names what is missing, and
#: `not-yet-established` says nobody has looked yet.
SECOND_SURFACE_STATES = (
    "compared",
    "named-not-run",
    "none-exists",
    "not-observable-with-current-authority",
    "not-yet-established",
)


@dataclass(frozen=True)
class Slice:
    """One question, and the collector mode that answers it."""

    name: str
    mode: str
    #: The site is the unit for most of these; TenantSites walks the tenant.
    needs_site: bool
    #: Sharing settings are a tenant property about a site, so that slice
    #: needs the admin centre as well as the site. Discovered by running it.
    needs_tenant: bool
    profile: str
    describes: str
    #: A fixture shaped like what this slice produces. The pairing between a
    #: slice and its profile is tested against it, because the first pairing
    #: written here was wrong and only a real run showed it: `sites` gathers
    #: inventory, not owners, and pointing it at the ownership profile
    #: produced 106 `unknown` results across 53 sites.
    #:
    #: ONE FIXTURE IS ONE SHAPE, AND A COLLECTOR CAN HAVE SEVERAL. The
    #: capability manifest reads this to say which rules a slice feeds, by
    #: running them against it, and a collector whose fixture shows one branch
    #: under-reports the rest: `permissions` collects a unique scope count in
    #: the branch that walks items, and the fixture it was paired with does
    #: not carry one, so the published catalogue said this collector fed one
    #: rule when it feeds three. `also_shaped_like` carries the other shapes,
    #: and the manifest takes the union.
    shaped_like: str
    also_shaped_like: tuple[str, ...] = ()
    #: Whether any rule consumes what this slice collects.
    #:
    #: The standing twin rule is that a collection path no rule can consume
    #: must not exist, and it holds: a path nobody reads is a maintenance cost
    #: with no output. `agents` is the first deliberate exception and it is
    #: recorded rather than smuggled past a test.
    #:
    #: Its evidence has no rule because the surface has no documented basis for
    #: one. Microsoft publishes nothing about how many agents an organisation
    #: should have or where they should live, so a threshold would be invented
    #: and a pass would mean nothing. The inventory is still worth collecting:
    #: the consumer is the report and any viewer, and `consumed_by` names it
    #: so that "no rule" never reads as "nobody looked".
    produces_findings: bool = True
    consumed_by: str = "governance rules"
    #: Whether `--output` is a directory or a single file.
    #:
    #: FOUND BY RUNNING IT. A slice that reads many resources writes one
    #: document per resource into a directory; a slice that reads one writes a
    #: file. The CLI accepted either for every slice, and the mismatch surfaced
    #: four seconds in as `Clear-Content is only supported on files.` -- an
    #: internal error from another language, to somebody with no way to know
    #: they passed the wrong kind of path.
    writes_many: bool = False
    #: Which Microsoft surface this slice reads, in that surface's own words.
    #:
    #: Declared rather than inferred, because nothing else in this repository
    #: knows it: the PowerShell collector names cmdlets and the Graph reader
    #: names paths, and a consumer asking "what does this product touch" was
    #: reading a prose table that nothing kept true.
    reads: tuple[str, ...] = ()
    #: The scopes this engine asks for when it signs a person in, where it
    #: names any. The Graph collectors ask for these, and the licensing
    #: collector asks Microsoft Graph PowerShell for the same list; the
    #: SharePoint and Exchange collectors name none, so this is empty for them.
    #:
    #: WHAT EACH KIND OF SIGN-IN NEEDS IS NOT THIS. It was, as one list for two
    #: identities, and under SharePoint it said `Sites.Read.All`, which PnP
    #: declares only for an application, and for some of those reads only.
    #: `data/access.json` holds a cell per kind with its resource, role and
    #: source, and a test holds these scopes to the delegated cell.
    permissions: tuple[str, ...] = ()
    #: What a run against a real tenant has established, as a value rather
    #: than a sentence. See `Live`.

    #: Anything about this slice's live state that the four words do not carry.
    #: Rendered after the sentence, never instead of it.
    live_note: str = ""

    #: HOW FAR VALIDATION WENT, WHICH IS A DIFFERENT AXIS FROM `live`.
    #: `live` says what was OBSERVED. These say what was CHECKED about the
    #: observation, and the two are not the same claim: a real acquisition
    #: proves the acquisition path and proves nothing about whether the fields
    #: mean what this engine says they mean. Written as prose once, they were a
    #: standard nobody could fail; declared here, a slice that claims nothing
    #: has to say so.
    #:
    #: What was done to check the evidence against what the product claims the
    #: fields mean. Empty is a real answer and the manifest publishes it.
    representation_checked: str = ""

    #: The second authoritative surface for this slice's central claim, named.
    #: NOT another client reading the same property: a cmdlet wrapping a REST
    #: call, a portal rendering a value and a surface documented as FOLLOWING a
    #: setting are consumers of one authority, and their agreement establishes
    #: nothing.
    second_surface: str = ""

    #: Where the comparison stands. `not-yet-established` is the honest default
    #: and is not the same sentence as `none-exists`.
    second_surface_state: str = "not-yet-established"

    #: What was found when two surfaces disagreed, and why. A divergence that
    #: was resolved by preferring the agreeable answer is not investigated.
    divergence: str = ""

    #: WHAT THIS SURFACE CANNOT SETTLE EVEN WHEN THE CALL SUCCEEDS.
    #:
    #: Not an error and not a refusal: a constraint that survives a 200. A
    #: cloud where the endpoint does not exist, a role that returns the object
    #: with a section silently missing, a licence tier below which the response
    #: is empty for a reason that is not absence. None of it is visible to the
    #: collector at runtime, so it is declared or it is lost.
    #:
    #: The candidate register carried this column from its first row and the
    #: manifest had nowhere to put it, which meant a surface acquired its known
    #: limitations while it was a candidate and lost them the day a collector
    #: was written for it -- the exact moment they start to matter.
    limitation: str = ""
    #: Whether a tenant address, when given, CHANGES WHAT THIS SLICE READS.
    #:
    #: `needs_tenant` says the slice cannot run without one. This says it can
    #: run either way and reads something different when it has one, which is
    #: not the same thing and had no way to be expressed.
    #:
    #: FOUND BY RUNNING IT. `spfx` reads a site collection app catalog or the
    #: tenant one, and the script already chose between them by whether it was
    #: given a tenant address. It never was: the argument is forwarded only
    #: when `needs_tenant` is true, and this slice declares false because a
    #: site catalog is a real target. So the tenant branch existed, was
    #: documented, and could not be reached from the command line. On the
    #: tenant this was first run against, the app catalog is the tenant one,
    #: and the collector answered `missing` for a catalog that is there.
    optional_tenant: bool = False
    #: Which collector answers this slice: `powershell` or `graph`.
    #:
    #: ONE REGISTRY AND TWO COLLECTORS. The alternative was a second list for
    #: Graph slices, and it would have meant a second `collect` command, a
    #: second manifest path and a second place to forget. What differs between
    #: the two is where the process runs and what it needs to authenticate;
    #: everything the manifest, the coverage and the reporting do with a slice
    #: is the same, so the difference is a field rather than a fork.
    source: str = "powershell"

    #: The Microsoft 365 surface this slice governs, from `domains.DOMAINS`.
    #: It is the surface GOVERNED and not the API read: `licensing` reads the
    #: directory through Graph and `agents` reads a SharePoint library, and
    #: neither belongs to the domain whose transport it happens to use. Without
    #: it the catalogue is a list of collectors, which answers "what did we
    #: write" and never "what of Microsoft 365 can this see".
    domain: str = "sharepoint"

    #: Which PowerShell collector answers this slice, relative to
    #: `collectors/powershell`. `source` says WHICH KIND of collector runs a
    #: slice; this says WHICH ONE. They were the same field for as long as
    #: there was one PowerShell entry point, and licensing is the second: it
    #: reads Graph, under different permissions, with a different sign-in.
    script: str = "sharepoint/Get-SpoEvidence.ps1"

    #: The parameter that carries the tenant address. `Get-SpoEvidence.ps1`
    #: takes a `-TenantUrl` because it opens a PnP session against the admin
    #: centre; the licensing collector takes a `-TenantHost` because it opens
    #: none and uses the address only to say which directory the evidence came
    #: from. Passing the wrong one is a parameter-binding error four seconds
    #: into a tenant run, which is why it is declared here.
    tenant_parameter: str = "-TenantUrl"

    #: Whether the collector accepts the certificate parameters app-only
    #: collection passes. The licensing collector takes a thumbprint from the
    #: machine store rather than a certificate file, and has never been run
    #: that way; sending it `-CertificatePath` would bind nothing. Sending it
    #: nothing is worse: with no certificate it signs a person in, so a run
    #: that names one is refused for it (`application_problem`).
    takes_certificate: bool = True

    #: The application a person signs in through, where it is not the
    #: registration `--client-id` names. The SharePoint collector hands that
    #: registration to PnP. The Exchange and licensing collectors hand their
    #: module no application when a person signs in, and each module signs the
    #: person in through its own, so `--client-id` decides nothing there.
    delegated_through: str = ""

    #: Whether an application sign-in names the organisation by its primary
    #: `.onmicrosoft.com` domain. Exchange Online does: Microsoft documents
    #: `Connect-ExchangeOnline -Organization` as taking "the primary
    #: .onmicrosoft.com domain of the organization", and no other value. The
    #: SharePoint collector's `-TenantId` takes a directory id or a domain.
    organization_is_a_domain: bool = False

    #: Whether the collector accepts a reporting `-Period`. Only licensing
    #: does, and only for the usage surface: a period is not a default this
    #: engine invents, so a caller that names none gets a document saying the
    #: usage report was not read.
    takes_period: bool = False

    @property
    def collector(self) -> Path:
        """The collector that runs this slice."""
        return packaged("collectors") / "powershell" / self.script

    @property
    def live(self) -> Live:
        """DERIVED FROM PROOF, NEVER DECLARED.

        This was a field, and a field is a sentence somebody wrote. It
        travelled from beside the collector into the capability manifest, out
        through the site's generator, and onto a public page as *read from a
        tenant, end to end* -- with nothing between the sentence and the page
        checking that a tenant had ever been read.

        It now comes from `data/live-proof.json`. A collector with no proof
        record is `none` whatever anybody believes about it, and deleting a
        record lowers the state that rested on it. The public claim is a
        consequence of the proof, rather than the proof a consequence of the
        claim.
        """
        from m365_governance.live_proof import established_state

        return Live[established_state(self.name).upper()]

    def live_sentence(self) -> str:
        """The live state as a person reads it: the state, then any note."""
        return f"{self.live}, {self.live_note}" if self.live_note else str(self.live)


SLICES = {
    s.name: s
    for s in [
        Slice(
            "agents",
            "Agents",
            domain="agents",
            needs_site=True,
            needs_tenant=False,
            profile="default",
            produces_findings=False,
            # SHIPPED TEXT. It named a particular private product, which put
            # that product's name into evidence a customer receives from a
            # public engine.
            consumed_by="the agent inventory in a report, and any viewer",
            describes="the Copilot agents in one site, and the sources each declares",
            shaped_like="site-agents-with-sources",
            reads=("Get-PnPWeb", "Get-PnPCopilotAgent"),
        ),
        Slice(
            "sites",
            "TenantSites",
            representation_checked=(
                "an enumerated read and a direct read of the same sites were "
                "compared, property by property"
            ),
            second_surface="the same sites read individually rather than enumerated",
            second_surface_state="compared",
            divergence=(
                "one site of five disagreed, in the dangerous direction. The "
                "vendor documents the cause: filtered enumeration does not "
                "populate that property and returns the enum zero member"
            ),
            needs_site=False,
            needs_tenant=True,
            profile="capacity",
            writes_many=True,
            describes="every site this identity can enumerate",
            shaped_like="site-storage-comfortable",
            reads=("Get-PnPTenantSite",),
            # WHAT EACH SIGN-IN NEEDS IS THE ACCESS RECORD'S. This declared
            # `AllSites.FullControl` once, as though an application held it,
            # and it is a delegated permission and no application role. The
            # admin API's own page names both kinds, each on SharePoint's
            # resource, and `data/access.json` carries them with that page.
            permissions=(),
        ),
        Slice(
            "owners",
            "SiteOwners",
            second_surface_state="none-exists",
            needs_site=True,
            needs_tenant=False,
            profile="ownership",
            describes="who administers one site",
            shaped_like="site-named-and-group-admins",
            reads=("Get-PnPWeb", "Get-PnPSiteCollectionAdmin"),
        ),
        Slice(
            "modernity",
            "Modernity",
            needs_site=True,
            needs_tenant=False,
            profile="modernisation",
            describes="how one site is built: template, branding, publishing",
            shaped_like="site-modern-publishing-on",
            reads=("Get-PnPWeb", "Get-PnPList", "Get-PnPFeature", "Get-PnPPage"),
        ),
        Slice(
            "sharing",
            "SiteSharing",
            needs_site=True,
            needs_tenant=True,
            profile="sharing",
            describes="what one site permits, and its default link",
            shaped_like="site-sharing-anyone-default-anyone",
            # Through the admin centre, and nothing else: the mode reads the
            # tenant's record of the site (see the collector). It declared
            # `Get-PnPWeb` and `Get-PnPSite` until 2026-12-26 and called neither.
            reads=("Get-PnPTenantSite -Identity",),
            permissions=(),
        ),
        Slice(
            "tenant-sharing",
            "TenantSharing",
            second_surface="Microsoft Graph GET /admin/sharepoint/settings",
            second_surface_state="not-observable-with-current-authority",
            needs_site=False,
            needs_tenant=True,
            profile="tenant-sharing",
            describes=(
                "what the organisation permits, which every site inherits by default"
            ),
            shaped_like="tenant-sharing-default-anyone-and-edit",
            reads=("Get-PnPTenant",),
            permissions=(),
        ),
        Slice(
            "activity",
            "Activity",
            second_surface=(
                "the site usage report, a separate pipeline published behind "
                "live activity"
            ),
            second_surface_state="named-not-run",
            needs_site=True,
            needs_tenant=True,
            profile="activity",
            describes="when a person last changed something on one site",
            shaped_like="site-activity-stale",
            reads=("Get-PnPWeb", "Get-PnPTenantSite"),
            permissions=(),
        ),
        Slice(
            "classification",
            "Classification",
            needs_site=True,
            needs_tenant=False,
            # ITS OWN PROFILE, NOT THE DEFAULT. This said a profile naming the
            # classification rules would repeat what the evidence already
            # says, while `classification.yaml` named them. The default selects
            # every rule, and one classification document returned four answers
            # and twelve `unknown` results from rules that never read it.
            profile="classification",
            describes="what a site records about the kind of content it holds",
            shaped_like="site-class-group-unlabelled",
            reads=("Get-PnPWeb", "Get-PnPSite"),
        ),
        Slice(
            "permissions",
            "UniquePermissions",
            needs_site=True,
            needs_tenant=False,
            profile="capacity",
            writes_many=True,
            describes="every visible list on a site, and its inheritance",
            shaped_like="list-within-limit",
            # The branch that walks items and counts unique scopes. Without
            # it the catalogue published this collector as feeding one rule,
            # and it feeds three.
            also_shaped_like=("list-scopes-within-recommended",),
            reads=("Get-PnPList", "Get-PnPListItem"),
        ),
        # SpfxCatalog only. The catalog is one call and feeds SPO-SPFX-001;
        # SpfxPages is a second, expensive mode whose evidence no rule reads
        # yet, so it stays a script-only mode rather than a slice that would
        # answer nothing about its own collection.
        Slice(
            "spfx",
            "SpfxCatalog",
            needs_site=True,
            needs_tenant=False,
            profile="spfx",
            describes="a site's app catalog: which solutions lag their version",
            shaped_like="site-spfx-behind",
            reads=("Get-PnPWeb", "Get-PnPApp"),
            # A tenant address is not required and is not ignored: with one
            # this reads the tenant app catalog, without one the site's own.
            optional_tenant=True,
            # CLASSIFIED ABOVE WHAT ITS OWN NOTE DESCRIBES, until 2026-08-21.
            # This was `FULL` while the note beside it said the finding branch
            # had never been produced — the capability declaring more than the
            # sentence under it, which is the shape this product exists to
            # refuse. The site read the classification and published "proved
            # against a real tenant".
            #
            # `NEGATIVE_ONLY` is what happened: the read is proved and the
            # branch that reports a finding is not. The value's description
            # said "absent or empty", which is a fact about the surface; what
            # decides is which path was exercised, and a full catalog with
            # nothing behind its version leaves the finding exactly as unproved
            # as an empty one does. The description is widened rather than a
            # fifth value added: the value already meant this.
            #
            # IT SAID BOTH SCOPES HAD BEEN OBSERVED, until 2026-12-26. The site
            # catalog of one solution is described by the commit that closed
            # this path (a1615d1) and by no record: the registry and the live
            # matrix hold the tenant catalog alone, and an observation nothing
            # records is not counted.
            live_note=(
                "a tenant catalog of ten solutions observed, none reporting an "
                "installed version, because a tenant catalog records installation "
                "per site. No recorded run has read a site catalog, so no "
                "solution has been compared with its catalog version and the "
                "finding branch has not been produced by a real catalog"
            ),
        ),
        Slice(
            "conditional-access",
            "ConditionalAccess",
            domain="entra",
            source="graph",
            needs_site=False,
            # The admin centre address, and not because Graph needs it. The
            # token says which DIRECTORY the session opened in; the host is the
            # organisation's address, and evidence collected here has to carry
            # the same tenant identity as evidence collected from SharePoint or
            # an assessment would hold two tenants that are one.
            needs_tenant=True,
            profile="default",
            writes_many=True,
            # IT PRODUCES ONE NOW, and the exception that used to sit here was
            # right about the thing it refused and wrong about the size of it.
            #
            # It said Microsoft publishes no normative conclusion about which
            # Conditional Access policies an organisation should have. That is
            # still true, and this engine still will not invent one: no rule
            # here says a tenant must require multifactor authentication for
            # administrators, because Microsoft does not say it in a form that
            # a machine may check and a threshold invented here would make a
            # pass mean nothing.
            #
            # `CA-STATE-001` asserts nothing of the kind. It reads the state
            # Microsoft publishes on the policy and reports what Microsoft says
            # that state does: a report-only policy is evaluated at every
            # sign-in and enforces neither grant controls nor session controls.
            # The question is not whether the organisation should have the
            # policy. It is whether the policy it has is doing anything, and an
            # organisation that believes a control is enforced when it is only
            # being measured has a gap no inventory would have shown it.
            #
            # THERE WAS A SECOND REASON THIS FAMILY HAD NO RULES, and it was not
            # editorial. The collector published each policy as one opaque fact
            # holding the whole Graph object, so no rule could address a field
            # inside it -- `conditional_access_policies.state` resolved to the
            # fact's own state and never to the policy's. See
            # `conditional_access.ADDRESSABLE`. A restraint and a defect had
            # been sitting on top of each other, and removing the restraint
            # alone would have produced a rule that evaluated `unknown` forever.
            produces_findings=True,
            consumed_by="governance rules",
            describes=(
                "the Conditional Access policies, named locations and Security "
                "Defaults state of one tenant"
            ),
            shaped_like="entra-conditional-access-mfa-for-admins",
            # THREE RULES NOW, EACH READING SOMETHING ELSE. One reads the state
            # and says whether the policy enforces anything at all; one reads
            # the user scope and says what a user scope does not reach; one
            # reads the exclusions and says whether there is a way back in.
            # A slice feeding three rules needs the shapes all three decide on.
            also_shaped_like=(
                "entra-conditional-access-everyone-no-exclusion",
                "entra-conditional-access-everyone-with-break-glass",
                "entra-conditional-access-scoped-to-a-group",
            ),
            reads=(
                "GET /v1.0/identity/conditionalAccess/policies",
                "GET /v1.0/identity/conditionalAccess/namedLocations",
                "GET /v1.0/policies/identitySecurityDefaultsEnforcementPolicy",
            ),
            permissions=("Policy.Read.All",),
        ),
        Slice(
            "applications",
            "Applications",
            domain="entra",
            source="graph",
            needs_site=False,
            needs_tenant=True,
            profile="default",
            writes_many=True,
            produces_findings=False,
            # AN ENUMERATION IS A READER. Microsoft documents how long a
            # credential may live and publishes no single position a rule
            # could hold every tenant to, so this feeds the operator listing
            # applications and the composed scenario about credentials that
            # are ending, and no rule yet.
            consumed_by=(
                "the application list an operator enumerates, and the "
                "application exposure inspection"
            ),
            describes=(
                "the application registrations in the directory, when each "
                "credential ends, and what each asks for"
            ),
            shaped_like="entra-applications-three-registered",
            also_shaped_like=(
                "entra-application-secret-ending",
                "entra-applications-refused",
            ),
            reads=(
                "GET /v1.0/applications"
                " ($select of eight properties; a credential's hint and a"
                " certificate's bytes are never kept)",
            ),
            permissions=("Application.Read.All",),
        ),
        Slice(
            "groups",
            "Groups",
            domain="entra",
            source="graph",
            needs_site=False,
            needs_tenant=True,
            profile="default",
            writes_many=True,
            produces_findings=False,
            # AN ENUMERATION IS A READER. This is the list of who answers for
            # a group-connected site and for a team, which the ownership
            # inspection joins to the site by the group's identifier.
            consumed_by=(
                "the group list an operator enumerates, and the ownership inspection"
            ),
            describes=(
                "the Microsoft 365 groups in the directory, and how many "
                "owners and members each has, by kind and never by name"
            ),
            shaped_like="entra-groups-three-listed",
            also_shaped_like=(
                "entra-group-single-owner",
                "entra-groups-refused",
            ),
            reads=(
                "GET /v1.0/groups ($filter to Microsoft 365 groups)",
                "GET /v1.0/groups/{id}/owners ($select=id)",
                "GET /v1.0/groups/{id}/members ($select=id)",
            ),
            permissions=("GroupMember.Read.All",),
        ),
        Slice(
            "service-principals",
            "ServicePrincipals",
            domain="entra",
            source="graph",
            needs_site=False,
            needs_tenant=True,
            profile="default",
            writes_many=True,
            produces_findings=False,
            # AN ENUMERATION IS A READER. The application exposure inspection
            # joins this to the registrations on the application identifier
            # both carry, which is how it tells an application of this
            # directory from one that belongs to somebody else.
            consumed_by=(
                "the service principal list an operator enumerates, and the "
                "application exposure inspection"
            ),
            describes=(
                "the service principals in the directory: whether each is "
                "enabled, whose application it is, and when its own "
                "credentials end"
            ),
            shaped_like="entra-service-principals-three-listed",
            also_shaped_like=(
                "entra-service-principal-of-another-organisation",
                "entra-service-principals-refused",
            ),
            reads=(
                "GET /v1.0/servicePrincipals"
                " ($select of eight properties; a credential's hint and a"
                " certificate's bytes are never kept)",
            ),
            permissions=("Application.Read.All",),
        ),
        Slice(
            "guests",
            "Guests",
            domain="entra",
            source="graph",
            needs_site=False,
            needs_tenant=True,
            profile="default",
            writes_many=True,
            produces_findings=False,
            # AN ENUMERATION IS A READER (charter, collector expansion of
            # 2026-11-11). Microsoft publishes no position on how many guests
            # a directory should hold, so there is no rule to write. The
            # operator listing guests is the consumer, and the composed
            # scenario about access from outside the organisation after them.
            consumed_by=(
                "the guest list an operator enumerates, and the external "
                "access inspection"
            ),
            describes=(
                "the guest accounts in the directory, by object id and never by name"
            ),
            shaped_like="entra-guests-three-accounts",
            also_shaped_like=(
                "entra-guest-invitation-pending",
                "entra-guests-refused",
            ),
            reads=(
                "GET /v1.0/users?$filter=userType eq 'Guest'"
                " ($select of six properties, none of which names a person)",
            ),
            permissions=("User.Read.All",),
        ),
        Slice(
            "tenant-governance",
            "TenantGovernance",
            domain="entra",
            source="graph",
            needs_site=False,
            needs_tenant=True,
            profile="default",
            writes_many=True,
            produces_findings=True,
            consumed_by="governance rules",
            describes=(
                "what every user in a tenant may do without asking, and how "
                "many accounts hold the role that may do anything"
            ),
            # THIS SLICE EXISTS BECAUSE OF AN ARITHMETIC NOBODY LIKED. The
            # catalogue was twenty-one SharePoint rules and five others, and
            # Microsoft documents no less about the rest of Microsoft 365 --
            # the rest was simply not being collected. Two surfaces, seven
            # rules, and not one of them is about a site.
            shaped_like="entra-authorization-policy-open-defaults",
            also_shaped_like=(
                "entra-authorization-policy-restrained",
                "entra-global-administrators-too-many",
                "entra-global-administrators-single-account",
                "entra-global-administrators-all-synced",
                "entra-global-administrators-healthy",
                # THE THIRD SURFACE. Which methods a tenant permits, and which
                # policy is deciding that at all -- three rules, and the shapes
                # they decide on are the ones where a method is on alone, where
                # neither is, and where the state did not arrive.
                "entra-authentication-methods-sms-enabled",
                "entra-authentication-methods-voice-enabled",
                "entra-authentication-methods-telephony-off",
                "entra-authentication-methods-premigration",
                "entra-authentication-methods-states-absent",
            ),
            reads=(
                "GET /v1.0/policies/authorizationPolicy",
                "GET /v1.0/policies/authenticationMethodsPolicy"
                " (the method configurations are expanded by the service, so"
                " this is one read and not one per method)",
                "GET /v1.0/roleManagement/directory/roleAssignments"
                " ($filter on the Global Administrator template, $select only)",
                "GET /v1.0/users/{id}?$select=id,onPremisesSyncEnabled"
                " (once per principal, so that no display name is ever received)",
            ),
            # EVERY READ THE SLICE MAKES, THE PROBE INCLUDED. The per-principal
            # probe reads `onPremisesSyncEnabled`, which no basic-profile scope
            # returns, and a delegated sign-in requests these and nothing else:
            # without `User.Read.All` every probe was refused by the scope list
            # this engine itself asked for.
            permissions=(
                "Policy.Read.All",
                "RoleManagement.Read.Directory",
                "Policy.Read.AuthenticationMethod",
                "User.Read.All",
            ),
            # WHAT THE READ CANNOT SEE, said where a reader meets the slice
            # rather than only inside the rules. Eligible assignments under
            # Privileged Identity Management are another surface with another
            # licence behind it, and a tenant using PIM well shows one
            # permanent Global Administrator here and holds eight more.
            second_surface=(
                "roleManagement/directory/roleEligibilityScheduleInstances, for "
                "the assignments Privileged Identity Management holds as "
                "eligible rather than active"
            ),
            limitation=(
                "the authentication methods policy publishes what a tenant "
                "permits and never what anybody registered or used. A method "
                "disabled here can still be the only one a user holds, and a "
                "method enabled here can have nobody on it: registration is a "
                "separate surface with a separate permission and this does not "
                "read it. The policy can also target a method at named groups, "
                "so a tenant-wide state is not a statement about who is in "
                "scope"
            ),
            second_surface_state="not-yet-established",
        ),
        Slice(
            "forwarding",
            "Forwarding",
            domain="exchange",
            script="exchange/Get-ExchangeEvidence.ps1",
            tenant_parameter="-TenantHost",
            takes_certificate=True,
            organization_is_a_domain=True,
            # `Connect-ExchangeOnline` with no `-AppId`, in both delegated forms.
            delegated_through="the ExchangeOnlineManagement module's own application",
            needs_site=False,
            needs_tenant=True,
            profile="default",
            produces_findings=True,
            describes=(
                "whether mail can leave this organisation automatically, and "
                "which of the three controls that govern it are in which position"
            ),
            shaped_like="exchange-forwarding-ambiguous-mode",
            also_shaped_like=(
                "exchange-forwarding-explicitly-off",
                "exchange-forwarding-remote-domains-allow",
            ),
            reads=(
                "Get-HostedOutboundSpamFilterPolicy",
                "Get-RemoteDomain",
            ),
            # THE SECOND SURFACE IS NAMED AND HAS NOT BEEN RUN. Microsoft Graph
            # exposes `hostedOutboundSpamFilterPolicy` through Tenant
            # Configuration Management, carrying `AutoForwardingMode` -- so the
            # same setting is readable two ways, under different permissions,
            # through a different endpoint.
            #
            # This collector reads the documented administration path. Whether
            # the two agree is a measurement nobody here has made, and `D72`
            # says a comparison state may not sit at `not-yet-established`
            # without the next measurement named. It is named.
            second_surface=(
                "Microsoft Graph Tenant Configuration Management: "
                "hostedOutboundSpamFilterPolicy"
            ),
            second_surface_state="named-not-run",
        ),
        Slice(
            "brand-center",
            "BrandCenter",
            needs_site=False,
            needs_tenant=True,
            profile="default",
            # ITS OWN DOMAIN, NOT THE DEFAULT ONE. Left to the default, this
            # surface was filed under SharePoint and the Brand Center domain
            # said this engine had no acquisition surface there at all.
            domain="brand-center",
            produces_findings=False,
            # THE THIRD RECORDED EXCEPTION, and the narrowest of them. Microsoft
            # publishes no conclusion about whether an organisation should
            # publish its brand assets anonymously, and there is none to invent:
            # a logo on a public CDN is the intended design, and something else
            # there is a decision only the organisation can make. What has no
            # answer is not the same as what has no consequence, which is why
            # this collects.
            consumed_by="the brand distribution surface in a report, and any viewer",
            describes=(
                "the organisation asset libraries a brand centre is built on, "
                "and the boundary its assets are published across"
            ),
            shaped_like="tenant-brand-center-public-cdn",
            reads=(
                "Get-PnPOrgAssetsLibrary",
                "Get-PnPTenantCdnEnabled -CdnType Public|Private",
                "Get-PnPTenantCdnOrigin -CdnType Public|Private",
                "Get-PnPTenantCdnPolicies -CdnType Public",
            ),
        ),
        Slice(
            "sites-sharing",
            "SiteSharingAll",
            needs_site=False,
            needs_tenant=True,
            profile="sharing",
            describes="what every enumerated site permits, read site by site",
            shaped_like="site-sharing-anyone-default-anyone",
            also_shaped_like=("site-sharing-read-refused",),
            writes_many=True,
            reads=("Get-PnPTenantSite", "Get-PnPTenantSite -Identity"),
            permissions=(),
        ),
        Slice(
            "sites-owners",
            "SiteOwnersAll",
            needs_site=False,
            needs_tenant=True,
            profile="ownership",
            describes="who administers every enumerated site, read site by site",
            shaped_like="site-named-and-group-admins",
            also_shaped_like=("site-owners-unreadable-by-application",),
            writes_many=True,
            reads=(
                "Get-PnPTenantSite",
                "Get-PnPTenantId -TenantUrl",
                "Get-PnPSiteCollectionAdmin",
            ),
            permissions=(),
        ),
        Slice(
            "sites-guests",
            "SiteGuestsAll",
            needs_site=False,
            needs_tenant=True,
            profile="default",
            produces_findings=False,
            # AN ENUMERATION IS A READER. This is the relation the external
            # access inspection could not make: which guest account a site has
            # met, by the directory's own identifier. No rule reads it,
            # because a guest in a site's list is not a guest with access.
            consumed_by=(
                "the list of guests per site an operator enumerates, and the "
                "external access inspection"
            ),
            describes=(
                "which guest accounts each enumerated site has met, by object "
                "id and never by name"
            ),
            shaped_like="site-guests-two-met",
            also_shaped_like=("site-guests-list-refused",),
            writes_many=True,
            reads=(
                "Get-PnPTenantSite",
                "Get-PnPTenantId -TenantUrl",
                "Get-PnPUser",
            ),
            permissions=(),
        ),
        Slice(
            "hubs",
            "HubSites",
            needs_site=False,
            needs_tenant=True,
            profile="default",
            produces_findings=False,
            # AN ENUMERATION IS A READER (charter, collector expansion of
            # 2026-11-11). Microsoft documents what a hub is and how to plan
            # one and publishes no position on how many there should be or how
            # each should be set, so there is no rule to write. The operator
            # listing hubs is the consumer, and the report after them.
            consumed_by="the hub list an operator enumerates, and a report",
            describes="the sites registered as hubs, and how each is set",
            shaped_like="tenant-hubs-two-registered",
            also_shaped_like=("site-hub-association-restricted",),
            writes_many=True,
            reads=("Get-PnPHubSite",),
            permissions=(),
        ),
        Slice(
            "customization",
            "Customization",
            needs_site=True,
            needs_tenant=False,
            # Its own profile, for the reason `classification` has one.
            profile="customization",
            # IT PRODUCES ONE NOW. `SPO-SCRIPT-001` reads whether the site
            # permits custom script, on Microsoft's documented advice and with
            # the consequence they state: script in a page runs as the person
            # visiting it, and what was inserted, where and by whom can no
            # longer be identified.
            #
            # THE EXCEPTION BELOW STILL HOLDS FOR THE REST OF THE FAMILY, and it
            # is why there is one rule here and not four. The rule says the site
            # permits custom script; it does not say the site is safe when it
            # does not, and the limitation carrying the nine extensions is on
            # the rule where a reader of a pass meets it.
            produces_findings=True,
            # The third recorded exception to the twin rule. Microsoft documents
            # each of these controls as reaching less than its name suggests,
            # and in two cases prints the limit itself: blocking custom script
            # stops nine file extensions, and preventing modern page creation
            # hides the entry points while users can still add pages from other
            # modern pages. A rule reading one of them as a verdict would
            # publish exactly the mistake the control invites.
            consumed_by="governance rules",
            describes=(
                "the surfaces by which executable content or customization can "
                "reach a page on one site"
            ),
            shaped_like="site-customization-surfaces-observed",
            reads=(
                "Get-PnPWeb -Includes EffectiveBasePermissions",
                "Get-PnPFeature -Scope Web",
                "Get-PnPList -Identity SitePages",
                # The tenant's record of the site, for `DenyAddAndCustomizePages`,
                # which no site read returns. Undeclared until 2026-12-26.
                "Get-PnPTenantSite -Identity",
            ),
        ),
        Slice(
            "licensing",
            "Licensing",
            representation_checked=(
                "the setting that claims reports will not name anybody was "
                "checked against a report, which returned rows and named nobody"
            ),
            # `none-exists` was wrong, and the capability map found it: assignment
            # is also published as a collection of its own, independent of the
            # user properties this slice reads. It is beta, so it is named and
            # not yet compared -- but `no second surface exists` and `the second
            # surface is not one a released product may depend on` are different
            # sentences, and only the second one is true.
            second_surface=(
                "admin/cloudLicensing/assignments, which publishes licence "
                "assignment as a collection rather than as a property of each "
                "user, and is available in beta only"
            ),
            second_surface_state="named-not-run",
            limitation=(
                "admin/reportSettings is served by the global service only: not "
                "by US Government L4, US Government L5 (DOD) or China operated "
                "by 21Vianet. In those clouds the concealment setting cannot be "
                "read at all, so whether a usage figure is identifiable stays "
                "unknown and no collector can close it"
            ),
            domain="licensing",
            script="licensing/Get-LicensingEvidence.ps1",
            tenant_parameter="-TenantHost",
            takes_certificate=False,
            # `Connect-MgGraph` with no `-ClientId`: Microsoft calls what it
            # signs in through "the default Microsoft Graph PowerShell
            # application".
            # https://learn.microsoft.com/powershell/microsoftgraph/authentication-commands
            delegated_through="the Microsoft Graph PowerShell SDK's own application",
            takes_period=True,
            needs_site=False,
            needs_tenant=True,
            profile="default",
            produces_findings=False,
            # The fourth. Concluding that a licence can be removed needs
            # evidence of use AND of dependency, and this reads the first at
            # best. The absence of the second is recorded as a fact so that a
            # usage figure cannot be read as an answer.
            consumed_by="the licensing evidence in a report, and any viewer",
            describes=(
                "what is assigned in one tenant, and whether the usage reports "
                "are permitted to name the people who hold it"
            ),
            shaped_like="tenant-assignment-observed",
            reads=(
                "Get-MgSubscribedSku",
                "Get-MgUser -Property assignedLicenses",
                "GET /v1.0/admin/reportSettings",
                "GET /v1.0/reports/getOffice365ActiveUserDetail",
            ),
            # What the collector asks a person for, and the test holds the two
            # equal. `Organization.Read.All` is added by the script only for
            # `-IncludeSubscriptions`, which this engine does not pass.
            permissions=(
                "LicenseAssignment.Read.All",
                "User.Read.All",
                "Reports.Read.All",
                "ReportSettings.Read.All",
            ),
            # ASSIGNMENT AND REPORT IDENTIFIABILITY WERE OBSERVED AGAINST A REAL
            # DIRECTORY; USAGE AND DEPENDENCY WERE NOT.
            live_note=(
                "assignment, report identifiability and one usage report were "
                "observed against a real directory; the report returned rows and "
                "named nobody, and dependency evidence is collected by nothing"
            ),
        ),
    ]
}


class State(StrEnum):
    """How a collection ended, in four words rather than a boolean.

    `ok` was the whole answer, and it is an exit code wearing a name. A run
    that reached two hundred of three hundred sites and then lost its
    connection had the same value as one that never authenticated: the first
    produced evidence worth two hundred sites, and the second produced nothing.

    That collapse is made nowhere else in this engine. Coverage keeps
    `requested` and `completed` apart and names why a fact was unavailable; a
    rule answers `unknown` rather than failing when the gap could change its
    answer. The collection outcome was the one place a partial result and a
    failure were indistinguishable.
    """

    COMPLETED = "completed"
    """Everything the slice asked for."""

    PARTIAL = "partial"
    """Usable evidence, and less of the estate than was asked for."""

    FAILED = "failed"
    """No usable artefact."""

    CANCELLED = "cancelled"
    """Stopped deliberately. What was already written is kept, and says so."""


@dataclass
class Outcome:
    slice_name: str
    returncode: int
    seconds: float
    written: list[Path]
    stdout: str
    stderr: str

    #: Wall clock, and separate from `seconds`, which is monotonic. A reader
    #: compares these against a tenant's own change history; a duration
    #: subtracted from them would be wrong, occasionally negative, whenever the
    #: clock was adjusted mid-collection.
    started_at: str = ""
    finished_at: str = ""

    #: Where the account of this collection was written, and None when there
    #: was no directory to write it into — a dry run, or a caller that asked
    #: for a single file.
    manifest_path: Path | None = None

    #: Set only when the caller stopped it. Nothing infers cancellation from an
    #: exit code: a collector killed by the network and one stopped by a person
    #: exit the same way, and only the caller knows which happened.
    cancelled: bool = False

    #: What the written documents said they could not read, one entry per
    #: document that fell short. Read from the artefacts rather than guessed
    #: from the exit code.
    incomplete: list[str] = field(default_factory=list)

    #: False for a dry run, which describes a command and reaches no tenant.
    #:
    #: A COLLECTION THAT NEVER RAN HAS NO STATE. The four states are all
    #: statements about what a collector managed to do, and a dry run gave one
    #: nothing to do: reading it as `failed` would report a tenant as unread by
    #: a collection nobody asked to run, and as `completed` would be worse.
    attempted: bool = True

    @property
    def state(self) -> State:
        if not self.attempted:
            raise ValueError(
                "this is a dry run: it describes the command and reaches no "
                "tenant, so there is no collection to be in a state. The "
                "command is in `stdout`."
            )
        if self.cancelled:
            return State.CANCELLED
        if not self.written:
            # NO ARTEFACT IS `failed`, WHATEVER THE EXIT CODE. A clean exit that
            # produced nothing used to read as `completed`, which told a
            # consumer everything had been read by a collection that wrote
            # nothing down — the rounding-up these states exist to stop, made by
            # the type meant to stop it.
            #
            # A tenant with nothing in it lands here too, and that is the right
            # side of the line: the collection has no evidence to offer, and a
            # consumer that has to establish whether an estate is empty or was
            # never read should be told that nobody wrote anything, not that
            # everything went well.
            return State.FAILED
        if self.returncode != 0:
            # A collector that died having written documents produced evidence
            # worth exactly those documents. Calling that `failed` throws away
            # what it did read, which is the collapse this type exists to end.
            return State.PARTIAL
        return State.PARTIAL if self.incomplete else State.COMPLETED

    @property
    def ok(self) -> bool:
        """Kept, and deliberately narrow: it means the process exited zero.

        Callers deciding what a collection produced want `state`. This answers
        a different and smaller question, and the two are not synonyms: a
        partial collection can exit zero and a cancelled one cannot.
        """
        return self.returncode == 0


def preflight() -> list[str]:
    """What is missing before anything reaches a tenant."""
    problems = []
    if not shutil.which("pwsh"):
        problems.append(
            "PowerShell 7 is not installed. Only collection needs it; the "
            "engine, the rules and the tests do not."
        )
    for missing in sorted(
        {s.script for s in SLICES.values() if s.source == "powershell"}
        - {s.script for s in SLICES.values() if s.collector.is_file()}
    ):
        problems.append(f"collector not found at {missing}")
    return problems


#: The one value Microsoft documents for an Exchange Online application
#: sign-in's `-Organization`: the organisation's primary domain.
#: <https://learn.microsoft.com/powershell/module/exchangepowershell/connect-exchangeonline>
ONMICROSOFT = re.compile(r"^[^\s./\\]+\.onmicrosoft\.com$", re.IGNORECASE)


def organization_problem(
    chosen: Slice, tenant_id: str | None, certificate_path: object
) -> str | None:
    """Why this slice cannot sign in as an application with this tenant id.

    `None` when it can, or when nothing here signs in as an application. The
    Exchange collector passed its `-TenantHost` as the organisation, which is
    the SharePoint address the evidence is filed under and names no Exchange
    organisation. It now passes `--tenant-id`, and a value Microsoft does not
    document for that parameter is refused here, before a process starts or a
    sign-in is attempted.
    """
    if not (chosen.organization_is_a_domain and certificate_path):
        return None
    if tenant_id and ONMICROSOFT.match(tenant_id.strip()):
        return None
    return (
        f"{chosen.name} signs in to Exchange Online, which names the "
        f"organisation of an application sign-in by its primary "
        f".onmicrosoft.com domain, and --tenant-id {tenant_id or '(none)'} is "
        f"not one. Pass that domain, for example contoso.onmicrosoft.com; the "
        f"SharePoint and Graph collections accept it too."
    )


def application_problem(chosen: Slice, certificate_path: object) -> str | None:
    """Why this slice cannot sign in as the application from a certificate file.

    `None` when it can, or when nothing here signs in as an application. The
    certificate was dropped from the arguments of a collector that cannot take
    one, and that collector, given no certificate, signs a person in: a run
    that named the application's certificate would have opened a sign-in for
    somebody, read with that person's permissions, and recorded the evidence
    as delegated. Nothing signs a person in on behalf of a run that named a
    certificate, so it is refused here, before a process starts.
    """
    if not certificate_path or chosen.takes_certificate:
        return None
    return (
        f"{chosen.name} cannot sign in as the application from "
        f"--certificate-path: its collector takes no certificate file, and "
        f"without one it signs a person in, which is not the identity this run "
        f"names. Collect it on its own without --certificate-path, signed in "
        f"as a person: m365g collect {chosen.name}."
    )


def _tenant_argument(chosen: Slice, tenant_url: str | None) -> str:
    """The tenant as this slice's collector takes it.

    `-TenantUrl` is an address the collector connects to, and goes as given.
    `-TenantHost` is not connected to: it is the host the evidence is filed
    under. It went as given too, so `https://contoso-admin.sharepoint.com`
    became the host, the native id and the display name of every Exchange and
    licensing document, while the SharePoint and Graph collections record
    `contoso.sharepoint.com` for the same tenant. One tenant, two hosts, and
    an assessment cannot tell that they are one.
    """
    if not tenant_url:
        return ""
    if chosen.tenant_parameter != "-TenantHost":
        return tenant_url
    from .connecting import tenant_host

    return tenant_host(tenant_url)


def run_slice(
    name: str,
    *,
    client_id: str,
    output: Path,
    site_url: str | None = None,
    tenant_url: str | None = None,
    device_login: bool = False,
    tenant_id: str | None = None,
    certificate_path: Path | None = None,
    certificate_password_env: str | None = None,
    count_unique_scopes: bool = False,
    period: str | None = None,
    dry_run: bool = False,
    on_progress: Callable[[str], None] | None = None,
) -> Outcome:
    """Run one slice against a tenant.

    `on_progress` receives each line the collector prints, as it prints it. It
    is optional and the default is silence, which is what a caller redirecting
    output wants.

    The output used to be buffered until the process exited. The collector
    writes progress, including how many sites an identity enumerated, and none
    of it reached the person waiting: `collect sites` against a large tenant
    printed nothing for however long it took and then printed everything. There
    was no stream to show, so nothing downstream could show one.
    """
    chosen = SLICES[name]
    if chosen.source != "powershell":
        # This function runs the PowerShell collector, and a slice answered by
        # another one would have produced a `-Mode` that collector has never
        # heard of. Refused here rather than four seconds into a process,
        # because a slice reaching the wrong collector is a routing defect and
        # not a tenant problem.
        raise ValueError(
            f"slice {name} is collected from {chosen.source}, not from the "
            f"PowerShell collector."
        )
    problem = application_problem(chosen, certificate_path)
    if problem:
        # Held here as well as where the command refuses it. Below, a
        # certificate the collector cannot take is left out of its arguments,
        # and a collector given none signs a person in.
        raise ValueError(problem)

    argv = [
        "pwsh",
        "-NoProfile",
        "-File",
        str(chosen.collector),
        "-Mode",
        chosen.mode,
        "-ClientId",
        client_id,
        "-OutputPath",
        str(output),
    ]
    if chosen.needs_site:
        argv += ["-SiteUrl", site_url or ""]
    if chosen.needs_tenant:
        argv += [chosen.tenant_parameter, _tenant_argument(chosen, tenant_url)]
    elif chosen.optional_tenant and tenant_url:
        # Given, so it decides the scope; absent, so the slice reads the site.
        argv += [chosen.tenant_parameter, _tenant_argument(chosen, tenant_url)]
    if chosen.takes_period and period:
        argv += ["-Period", period]
    if device_login:
        argv.append("-DeviceLogin")
    if certificate_path and chosen.takes_certificate:
        # App-only. The password never travels as a value: what crosses is the
        # NAME of an environment variable, and the collector reads it in its
        # own process.
        argv += ["-CertificatePath", str(certificate_path)]
        if tenant_id:
            argv += ["-TenantId", tenant_id]
        if certificate_password_env:
            argv += ["-CertificatePasswordEnv", certificate_password_env]
    if count_unique_scopes and chosen.mode == "UniquePermissions":
        argv.append("-CountUniqueScopes")

    if dry_run:
        # Printed before anything runs, because a collector reaching a tenant
        # is the one moment somebody might want to stop it. `attempted=False`,
        # so nothing downstream reads a state out of a collection that did not
        # happen, and no manifest is written: there is nothing to account for.
        return Outcome(name, 0, 0.0, [], " ".join(argv), "", attempted=False)

    before = _files(output)
    started_at = _now()
    started = time.monotonic()
    returncode, out, err, cancelled = _run(argv, on_progress)
    elapsed = time.monotonic() - started
    finished_at = _now()
    written = sorted(set(_files(output)) - set(before))

    outcome = Outcome(
        slice_name=name,
        returncode=returncode,
        seconds=elapsed,
        written=written,
        stdout=out,
        stderr=err,
        cancelled=cancelled,
        incomplete=incomplete_coverage(written),
        started_at=started_at,
        finished_at=finished_at,
    )

    # Written whatever happened, including a collection that produced nothing:
    # a failure that leaves no trace is a failure a consumer has to reconstruct
    # from an empty directory, which is the inference this contract exists to
    # remove.
    outcome.manifest_path = write_manifest(
        outcome,
        directory=_collection_directory(output),
        client_id=client_id,
        site_url=site_url,
        tenant_url=tenant_url,
        device_login=device_login,
        certificate_path=certificate_path,
    )

    # THE RUN LEAVES ITS OWN PROOF, because a step somebody has to remember is
    # a step that gets skipped -- and the one time it was skipped, a collector
    # was corrected by a real directory and the record of that run does not
    # exist. See `docs/COLLECTOR-LIVE-MATRIX.md`, the customization row.
    #
    # The draft lands BESIDE THE EVIDENCE and not in this package. It is not a
    # live state: `establishes` is empty and a person fills it in after the
    # steps in `docs/LIVE-VALIDATION.md`, because a run proves an acquisition
    # and not that what came back was read correctly. A collector that wrote
    # its own verdict would be the claim produced by the thing it is a claim
    # about, which is the arrangement the registry was built to end.
    write_proof_draft(outcome, name=name, output=output)
    return outcome


def write_proof_draft(outcome: Outcome, *, name: str, output: Path) -> Path | None:
    """The sanitized record this run supports, written where the run wrote.

    Failure here never fails a collection. The evidence is the point of the
    command and a draft that could not be written is worth a line on the
    outcome, not a run thrown away after it reached a tenant.
    """
    from m365_governance import live_proof

    try:
        draft = live_proof.draft_from_run(
            outcome,
            collector=name,
            acquisition_method="microsoft-graph"
            if SLICES[name].source == "graph"
            else "pnp-powershell",
        )
        where = _collection_directory(output) / "live-proof-draft.json"
        where.write_text(
            json.dumps(draft, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        return where
    except OSError:
        return None


def _run(
    argv: list[str], on_progress: Callable[[str], None] | None
) -> tuple[int, str, str, bool]:
    """Run it, and hand each line over as it arrives.

    stderr is merged into stdout on purpose. Reading two pipes without select
    or threads deadlocks the moment either fills its buffer, and a collector
    that hangs at four hundred sites because nobody drained stderr would be a
    worse defect than the silence this replaces. The collector's own failure
    messages are therefore in the stream too, which is where somebody watching
    wants them.

    KeyboardInterrupt is a cancellation and not a crash: the child is asked to
    stop, whatever it already wrote to disk stays there, and the outcome says
    it was cancelled rather than that it failed.
    """
    lines: list[str] = []
    cancelled = False
    with subprocess.Popen(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    ) as child:
        try:
            assert child.stdout is not None
            for line in child.stdout:
                line = line.rstrip("\n")
                lines.append(line)
                if on_progress is not None:
                    on_progress(line)
            returncode = child.wait()
        except KeyboardInterrupt:
            child.terminate()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
            cancelled = True
            returncode = child.returncode if child.returncode is not None else 130

    return returncode, "\n".join(lines), "", cancelled


def incomplete_coverage(written: list[Path]) -> list[str]:
    """Which of these documents read less than they set out to.

    Read from the artefacts, never inferred from the exit code. Every evidence
    document records `requested` against `completed`, and the difference is the
    engine's own account of what it did not see. A caller that guessed at
    partial from the number of files on disk would be inventing governance
    meaning from a side effect.

    A document this cannot parse is reported rather than skipped: a file that
    is not readable evidence is a reason to doubt the collection, and staying
    quiet about it would be the same rounding-up the outcome states exist to
    stop.
    """
    # Said once per reason, with the documents it is in counted. A delegated
    # enumeration of 53 sites wrote 53 documents with one gap between them, and
    # the run printed that sentence 53 times with a different file name in
    # front of it (observed against a tenant on 2026-12-26), which buries the
    # one fact the reader needed. Nothing is lost: every document carries its
    # own coverage, and the manifest names every document it wrote.
    said: dict[str, list[str]] = {}
    for path in written:
        document = _evidence(path)
        if document is None:
            said.setdefault("cannot be read as evidence", []).append(path.name)
            continue
        coverage = document.get("coverage")
        if not isinstance(coverage, dict):
            said.setdefault("no coverage recorded", []).append(path.name)
            continue
        missing = sorted(
            set(coverage.get("requested") or []) - set(coverage.get("completed") or [])
        )
        if missing:
            unavailable = coverage.get("unavailable") or {}
            # The two fields, read out. It used to interpolate the whole entry,
            # so a sentence a person was meant to read arrived as a Python dict
            # repr, quotes and braces included, in the manifest and on stdout.
            reasons = "; ".join(
                f"{area}: {_reason(entry)}"
                for area, entry in unavailable.items()
                if area in missing
            )
            gap = f"{', '.join(missing)} not read"
            if reasons:
                gap += f" ({reasons})"
            said.setdefault(gap, []).append(path.name)
    return [
        f"{names[0]}: {gap}"
        if len(names) == 1
        else f"{len(names)} of {len(written)} documents: {gap}"
        for gap, names in said.items()
    ]


def _reason(entry: Any) -> str:
    """Why an area was not read, as a sentence rather than as a structure."""
    if not isinstance(entry, dict):
        return str(entry)
    state, detail = entry.get("state"), entry.get("detail")
    return f"{state} — {detail}" if state and detail else str(detail or state or entry)


# ---------------------------------------------------------------------------
# the manifest: what the collection did, beside the evidence it produced
# ---------------------------------------------------------------------------


def build_manifest(
    outcome: Outcome,
    *,
    directory: Path,
    client_id: str,
    site_url: str | None,
    tenant_url: str | None,
    device_login: bool,
    certificate_path: Path | None = None,
) -> dict[str, Any]:
    """The account of one collection, as a document.

    EVERYTHING HERE IS EITHER A FACT ABOUT THE INVOCATION OR READ BACK FROM THE
    ARTEFACTS. Nothing is inferred from the exit code, which is published raw
    and consumed as a verdict by nobody: the tenant, the identity kind, the
    collector version and the coverage all come from documents that were
    actually written, and are null or empty where none were.
    """
    chosen = SLICES[outcome.slice_name]
    documents = [(path, _evidence(path)) for path in outcome.written]

    body: dict[str, Any] = {
        "$schema": registry.contract("collection"),
        "state": str(outcome.state),
        "because": _because(outcome, documents),
        "slice": {
            "name": chosen.name,
            "mode": chosen.mode,
            "describes": chosen.describes,
            "profile": chosen.profile,
        },
        "started_at": outcome.started_at,
        "finished_at": outcome.finished_at,
        "seconds": round(outcome.seconds, 3),
        "exit_code": outcome.returncode,
        "requested": {"site_url": site_url, "tenant_url": tenant_url},
        "observed": _observed_tenant(documents),
        "identity": {
            "kind": _identity_kind(documents),
            "client_id": client_id,
            "device_login": device_login,
            # HOW, not what with. A path names a file an administrator can
            # find; the certificate, the key and the password never appear in
            # a manifest a recipient reads.
            "method": (
                "certificate"
                if certificate_path
                else "device-code"
                if device_login
                else "interactive"
            ),
        },
        "acquisition": "collected",
        "versions": {
            "engine": _engine_version(),
            "contract": _contract_version(),
            "collector": _collector_version(documents),
        },
        "coverage": _union_coverage(documents),
        "artefacts": [_artefact(path, parsed, directory) for path, parsed in documents],
    }

    value = canonical.digest({k: body[k] for k in DIGESTED})
    body["collection_id"] = value
    body["digest"] = {
        "algorithm": canonical.ALGORITHM,
        "value": value,
        "covers": list(DIGESTED),
    }
    return body


def write_manifest(
    outcome: Outcome,
    *,
    directory: Path,
    client_id: str,
    site_url: str | None,
    tenant_url: str | None,
    device_login: bool,
    certificate_path: Path | None = None,
) -> Path | None:
    """Write the manifest beside the evidence, without replacing another one.

    The directory is created where it does not exist, because a collection that
    failed before writing anything is exactly the case a consumer most needs an
    account of, and refusing to record it would leave an empty directory to be
    interpreted.
    """
    manifest = build_manifest(
        outcome,
        directory=directory,
        client_id=client_id,
        site_url=site_url,
        tenant_url=tenant_url,
        device_login=device_login,
        certificate_path=certificate_path,
    )

    directory.mkdir(parents=True, exist_ok=True)
    path = directory / MANIFEST
    if path.exists() and _collection_id(path) != manifest["collection_id"]:
        # A second collection in a directory that already holds one. The first
        # one's account stays exactly where it is: overwriting it would destroy
        # the only record that it was partial.
        path = directory / f"collection-manifest.{manifest['collection_id'][:12]}.json"

    path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return path


def manifests(evidence: Path) -> list[dict[str, Any]]:
    """Every collection manifest under a path, as documents.

    THE ABSENCE OF ONE IS NOT A CLAIM ABOUT COMPLETENESS. Evidence collected
    before this contract existed, or exported from somewhere else, carries no
    manifest, and a caller reading an empty list here learns that nobody said —
    never that everything was read.
    """
    if evidence.is_file():
        found = [evidence] if evidence.name.startswith("collection-manifest") else []
    elif evidence.is_dir():
        found = sorted(evidence.rglob(MANIFEST_GLOB))
    else:
        return []

    documents = []
    for path in found:
        try:
            documents.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            # A manifest that cannot be read is reported by the schema layer
            # when something validates it. Here it is simply not an account.
            continue
    return documents


def _collection_id(path: Path) -> str | None:
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("collection_id")
    except (OSError, json.JSONDecodeError):
        return None


def _because(outcome: Outcome, documents: list[tuple[Path, dict | None]]) -> list[str]:
    """Why the state is what it is, in the order the facts were established."""
    reasons = []
    if outcome.cancelled:
        reasons.append("the caller stopped the collector")
    if outcome.returncode != 0 and not outcome.cancelled:
        reasons.append(f"the collector exited {outcome.returncode}")
    reasons.append(f"{len(outcome.written)} evidence documents were written")
    unreadable = [path.name for path, parsed in documents if parsed is None]
    for name in unreadable:
        reasons.append(f"{name} could not be read back as evidence")
    reasons.extend(outcome.incomplete)
    if outcome.state is State.COMPLETED:
        reasons.append("every area each document requested was read")
    return reasons


def _artefact(path: Path, parsed: dict | None, directory: Path) -> dict[str, Any]:
    raw = path.read_bytes() if path.is_file() else b""
    try:
        relative = path.relative_to(directory)
    except ValueError:
        # Written outside the directory the manifest sits in. Rare, and the
        # absolute path is the truthful answer rather than a `..` chain that
        # stops resolving the moment either end moves.
        relative = path
    return {
        "path": str(relative).replace("\\", "/"),
        "digest": hashlib.sha256(raw).hexdigest(),
        "bytes": len(raw),
        "readable": parsed is not None,
    }


#: Files a collector writes BESIDE its evidence, which are not evidence.
#:
#: ONE LIST, READ BY EVERYTHING THAT WALKS AN OUTPUT DIRECTORY. There were two
#: copies of this rule -- one here and one in the command line -- and only the
#: first knew about the second name. `run` therefore wrote a live-proof draft
#: into the evidence folder and then refused its own output: "the evidence does
#: not match the schema. This is a defect in the collector". It was a defect in
#: the list, and the one-command path was broken for every slice that records a
#: proof.
NOT_EVIDENCE = ("collection-manifest", "live-proof-draft")


def is_evidence(path: Path) -> bool:
    """Whether a `.json` under an output directory is a document to evaluate."""
    return not path.name.startswith(NOT_EVIDENCE)


def _union_coverage(documents: list[tuple[Path, dict | None]]) -> dict[str, Any]:
    """The artefacts' coverage, unioned by area name and never counted.

    An area is `completed` only where every document that asked for it read it.
    One document reading an area another could not is not the collection having
    got all of it.
    """
    requested: set[str] = set()
    completed: set[str] = set()
    missing: set[str] = set()
    unavailable: dict[str, Any] = {}

    for _path, parsed in documents:
        coverage = (parsed or {}).get("coverage")
        if not isinstance(coverage, dict):
            continue
        asked = set(coverage.get("requested") or [])
        done = set(coverage.get("completed") or [])
        requested |= asked
        completed |= done
        missing |= asked - done
        for area, reason in (coverage.get("unavailable") or {}).items():
            if isinstance(reason, dict) and area not in unavailable:
                unavailable[area] = {
                    "state": reason.get("state"),
                    "detail": reason.get("detail"),
                }

    return {
        "requested": sorted(requested),
        "completed": sorted(completed - missing),
        "unavailable": unavailable,
    }


def _observed_tenant(documents: list[tuple[Path, dict | None]]) -> dict | None:
    for _path, parsed in documents:
        tenant = ((parsed or {}).get("provenance") or {}).get("tenant")
        if isinstance(tenant, dict):
            return tenant
    return None


def _identity_kind(documents: list[tuple[Path, dict | None]]) -> str:
    kinds = {
        ((parsed or {}).get("provenance") or {}).get("identity_kind")
        for _path, parsed in documents
    }
    kinds.discard(None)
    # One kind or none. Two would mean one collection ran under two identities,
    # which this engine has no way to produce and would not summarise if it did.
    return kinds.pop() if len(kinds) == 1 else "not-established"


def _collector_version(documents: list[tuple[Path, dict | None]]) -> str | None:
    for _path, parsed in documents:
        version = ((parsed or {}).get("provenance") or {}).get("collector_version")
        if isinstance(version, str):
            return version
    return None


def _engine_version() -> str:
    from . import __version__

    return __version__


def _contract_version() -> str:
    manifest = packaged("generated") / "manifest.json"
    try:
        return json.loads(manifest.read_text(encoding="utf-8"))["contract_version"]
    except (OSError, KeyError, json.JSONDecodeError):
        # The bundle is generated and committed; an installation without it is
        # still a working engine, and saying so beats inventing a version.
        return "not-published"


def _evidence(path: Path) -> dict | None:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return document if isinstance(document, dict) else None


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _collection_directory(output: Path) -> Path:
    """Where the account of this collection goes.

    `--output` is a directory for the slices that write many documents and a
    file for the ones that write one, and the difference is not declared
    anywhere: it is probed. A path that does not exist yet is the failure case,
    and a `.json` suffix is the only signal available for it.
    """
    if output.is_dir():
        return output
    if output.suffix.lower() == ".json":
        return output.parent
    return output


def _files(output: Path) -> list[Path]:
    """The evidence under a path. A collector's own bookkeeping never counts.

    Without this exclusion a second collection into one directory would read
    the first one's manifest as a document it had just written, digest it as
    evidence, and report it as having no coverage.
    """
    if output.is_dir():
        return sorted(path for path in output.rglob("*.json") if is_evidence(path))
    return [output] if output.exists() else []
