# Collector live-validation matrix

**Every collector is proved against a tenant, not only against fixtures.**
Offline tests close the logic; a run closes the integration. A collector with
green tests and no live run has been proved to behave as somebody believed the
API behaves.

> **No collector counts as closed on offline tests alone.** Each one needs a
> positive live proof against the test tenant, and where it makes sense a
> negative live proof with a limited identity.

The tenant is not named here: this repository is public.

## State vocabulary

| State | Means |
|---|---|
| `not live-validated` | offline tests only |
| `negative path validated` | a typed refusal was observed, no successful read |
| `provider live-validated, slice not live-validated` | the transport underneath read a real tenant, this slice's own path did not |
| `partially live-validated` | this slice's own path read a real tenant for some of the areas it covers, and never ran for the others |
| `live-validated` | the path that produces this slice's evidence, including the branch that reports a finding where a rule reads it, was observed against a real tenant |

The five states are the capability manifest's `live_validation_state`, written
as the manifest writes them. `fully live-validated` was a sixth phrase for the
same state and is retired.

## The matrix

Recorded 2026-08-17 unless stated. `n.a.` means the surface has no pagination
to exercise.

| Collector | Offline | Live + | Live − | Pagination | Rules it supports | Status |
|---|---|---|---|---|---|---|
| `sites` | ✓ | `partial`, 11 docs; `partial` enumeration, 53 docs, 2026-12-26 on PnP.PowerShell 3.5.0 | `failed` under `AllSites.Read` | none at 53 items | `SPO-SITE-003` | **live-validated** |
| `owners` | ✓ | `completed`, 1 doc | — | n.a. | `SPO-SITE-001`, `SPO-SITE-002` | **live-validated** |
| `modernity` | ✓ | `completed`, `pages` + `web` | — | n.a. | `SPO-MODERN-001/003/004` | **live-validated** |
| `classification` | ✓ | `completed` | — | n.a. | `SPO-CLASS-001/002/003/004` | **live-validated** |
| `sharing` | ✓ | `completed` | — | n.a. | `SPO-SHARE-001/002/005` | **live-validated** |
| `activity` | ✓ | `completed` | — | n.a. | `SPO-ACTIVITY-001` | **live-validated** |
| `permissions` | ✓ | `completed`, 17 docs | — | n.a. | `SPO-LIST-001/002/003` | **live-validated** |
| `agents` | ✓ | 0 agents, 2026-08-10 | — | n.a. | **none**, by decision | **live-validated** |
| `tenant-sharing` | ✓ | 3 properties, 2026-08-08; both rules decided over a delegated read, 2026-12-26 | — | n.a. | `SPO-SHARE-003`, `SPO-SHARE-004` | **live-validated** |
| `spfx` | ✓ | a tenant catalog of 10 solutions, 2026-11-11; no site catalog | not observed: the `403` of 2026-08-08 was a read this collector does not make | n.a. | `SPO-SPFX-001` | **partially live-validated** |
| `conditional-access` | ✓ | `completed`, 11 docs: every area it covers, none refused, 2026-08-24; 30 results, 6 `fail` | `403` without `Policy.Read.All`, 2026-08-17 | none at 10 items | `CA-STATE-001`, `CA-SCOPE-001`, `CA-RECOVERY-001` | **live-validated** |
| `customization` | ✓ | `completed`, 1 doc, every fact observed, 2026-11-11 | — | n.a. | `SPO-SCRIPT-001` | **live-validated** |
| `sites-sharing` | ✓ | `partial` enumeration, 53 docs, each site read by its own address, 2026-11-11; read again 2026-12-26, when `SPO-SHARE-001` passed and failed | — | none at 53 sites | `SPO-SHARE-001/002/005` | **live-validated** |
| `applications` | ✓ | 46 registrations, every credential list returned, 2026-11-11 | not observed | one page; paging proved against a stand-in only | **none**, by decision | **live-validated** |
| `groups` | ✓ | 23 groups, owners and members read for each, 2026-11-12 | not observed | one page; paging proved against a stand-in only | **none**, by decision | **live-validated** |
| `service-principals` | ✓ | 805 service principals, every ownership branch observed, 2026-11-12 | not observed | one page; paging proved against a stand-in only | **none**, by decision | **live-validated** |
| `guests` | ✓ | 1 guest account, 2026-11-11 | not observed | one page; paging proved against a stand-in only | **none**, by decision | **live-validated** |
| `sites-owners` | ✓ | `partial` enumeration, 53 docs: 30 answered, 17 answered nothing, 2026-11-11 | 6 sites refused to open, each a document | none at 53 sites | `SPO-SITE-001/002` | **live-validated** |
| `sites-guests` | ✓ | `partial` enumeration, 53 docs: 31 returned their list of users, 2026-11-12 | 22 sites refused, each a document | none at 53 sites | **none**, by decision | **live-validated** |
| `hubs` | ✓ | 2 hubs, every fact observed, 2026-11-11 | — | n.a. | **none**, by decision | **live-validated** |
| `brand-center` | ✓ | `completed`, 1 doc: the tenant's brand centre settings, 2026-08-24 | not observed | n.a. | **none**, by decision | **live-validated** |
| `tenant-governance` | ✓ | `completed`, 3 docs: all three areas, none refused, 2026-08-24; 13 results, 4 `fail`, none `unknown` | not observed | n.a. | `ENTRA-AUTH-001/002/003/004/005/006`, `ENTRA-GUEST-001`, `ENTRA-METHOD-001/002/003`, `ENTRA-ROLE-001/002/003` | **live-validated** |
| `forwarding` | ✓ | 1 outbound policy and 1 remote domain, every fact it reads observed, 2026-11-12; both rules decided | not observed | n.a. | `EXO-FORWARD-001`, `EXO-FORWARD-002` | **live-validated** |
| `licensing` | ✓ | assignment, report identifiability and one usage report, 2026-08-22 — the report returned rows and named nobody | Graph modules absent → `not-supported` naming them; a concealed report is a positive read, not a refusal | one reporting window | **none**, by decision | **partially live-validated** |

### The row that was under investigation was settled by running it

`customization` read `not observed` in both live columns while the collector
that fills it carried a comment saying a defect had been found by provoking the
state in a tenant. No record of that run survives, and a comment is evidence of
intent and not the record, so the row stayed `not live-validated`.

**What settled it was the run, not the adjudication.** On 2026-11-11 the slice
was collected from a real tenant through a kept delegated session: one site,
every fact it publishes observed, and `SPO-SCRIPT-001` passing on a site where
custom script is blocked. The record is in `data/live-proof.json`. The earlier
run remains unrecorded and establishes nothing; the branch it described, a site
that permits custom script, has still not been recorded against a directory.

**The gap that allowed it is closed.** Nothing read this document until
`tests/test_live_matrix.py` existed, so a row could disagree with the manifest
indefinitely. It now cannot: the status column is checked against the state the
capability manifest publishes, and a collector feeding a rule can no longer
claim it feeds none.

### What this table answers immediately

**Is this collector ready for production?** The Status column.

**Which rules depend on it?** The rules column. `agents` is the deliberate
exception: it produces an inventory that no rule reads, because Microsoft
publishes no normative position on how many agents an organisation should have,
and `consumed_by` names the report instead.

**If it fails, what becomes `unknown`?** The rules in its row. `SPO-SPFX-001`
is the live case: on 2026-11-11 `spfx` returned a tenant catalog, which records
no installed version, so the rule consumed real evidence and answered `unknown`.
It has not yet decided against a directory.

## What the evaluations produced, which is the other half of the proof

A collector that reads is not a collector that produces a governance answer.
Every document above was evaluated against its own profile:

| Collector | Outcomes |
|---|---|
| `owners` | 1 `fail`, 1 `unknown` |
| `modernity` | 3 `pass` |
| `classification` | 2 `fail`, 11 `unknown`, 2 `not-applicable` |
| `sharing` | 1 `pass`, 2 `not-applicable` |
| `activity` | 1 `pass` |
| `permissions` | 13 `pass`, 34 `unknown`, 4 `not-applicable` |

**`unknown` outnumbers `pass` on two of the six**, and that is the product
working rather than failing: a rule that cannot decide from what was read says
so instead of passing. A run that had returned green everywhere would be the
result worth distrusting.

**All eleven now have a positive live read.** `spfx` read a tenant catalog in
November. The `403 Forbidden` this row once carried for August came from
`Get-PnPEntraIDAppPermission`, which the sandbox validation ran beside the
collectors and the collector never calls, so it was never this collector's
refusal.

Before this file existed, five collectors had never been read from a tenant at
all and nobody could say which five.

## What `sites` proved, and it is the pair that matters

The same collector, the same tenant, two identities:

```text
AllSites.Read       ->  failed,  0 artefacts, observed: null, manifest still written
AllSites.FullControl ->  partial, 11 artefacts, coverage naming the gap
```

**Neither produced `completed` and neither produced an empty estate.** The
`partial` carries the collector's own sentence: eleven sites enumerated by a
delegated identity, and the ones it cannot see are absent from the run with
their number not knowable from there.

## Defects only a live run found

### 1. `--output` accepts a directory for a slice that writes one file

`collect owners --output <directory>` fails with a raw PowerShell error:

```text
Clear-Content is only supported on files.
```

Slices that read many resources write into a directory; slices that read one
write a file. **The CLI accepts either for every slice and the mismatch
surfaces as an internal error from another language.** A person reading that
line has no way to know they passed the wrong kind of path.

The engine already knows which slices are which: `Slice.needs_site` is a good
proxy and `shaped_like` is exact. This should be a typed refusal before the
process starts, not a `Set-Content` failure four seconds in.

**Fixed.** `Slice.writes_many` declares which slices read many resources, and
`collect` refuses the wrong kind of path before starting the process, naming
what to pass instead. Two slices write many — `sites` and `permissions` — and a
test freezes that set so the refusal is a property of the contract rather than
a heuristic over a name.

### 2. Live validation costs one interactive sign-in per collector

Each `collect` invocation spawns its own PowerShell process and authenticates
again. Validating ten collectors means ten browser prompts for the tenant
owner, which is the most expensive resource in this process and the reason
this matrix is being filled one row at a time rather than in a loop.

There is no way today to open one session and drive several slices through it.
That is a real gap in the collector's design for live validation, and it is
recorded here because it shapes how long this matrix takes to close.

## The maturity gate

**This file is a gate, not a photograph of one slice.** A collector's row is
what says whether it may be relied on, and a row that does not exist is an
answer too.

> **No new collector enters this repository without:**
>
> - complete offline tests, covering the whole answer matrix;
> - a row in this file;
> - a positive live proof, or an explicit `needs-tenant-validation` with the
>   reason it could not be obtained;
> - the list of rules it supports, or a statement that it supports none and
>   why.

**No rule depends on a collector that has only been simulated.** A collector at
`not live-validated` may ship evidence and may be evaluated; a rule written on
its output is a governance conclusion resting on a belief about an API.

## The outstanding gaps, ranked

### 1. Real pagination, never exercised

The only gap that spans every collector. Eleven sites and ten policies produced
no next link, so the client's paging is proved offline and unproved live. It
does not block shipping; it stays unproved until a tenant large enough exists.

### 2. `spfx` has read a tenant catalog and never a site catalog

**Not a defect in the collector.** One tenant returned its tenant catalog in
November. The August refusal once listed here was of the SPFx service
principal's API permissions, a different read. A tenant catalog
records installation per site, so `SPO-SPFX-001` consumed that evidence and
answered `unknown`. The comparison it exists to make needs a site catalog,
which no recorded run has read.

## Gaps this record carried that a run or a release has closed

- **One interactive sign-in per collector.** Six collectors were once proved
  at the cost of six browser prompts. Closed in 1.0.0b10: `m365g login` keeps
  one session, and every SharePoint collection and every Microsoft Graph read
  reuses it ([sessions](CLI.md#sessions)).
- **The `conditional-access` slice had not itself run against a tenant.** The
  provider had read ten policies, one named location and the Security Defaults
  state, and that was a different claim. Closed on 2026-08-24: the slice
  collected every area it covers with none refused, its three rules decided
  from that evidence, and the record is in `data/live-proof.json` beside the
  provider's earlier read, which stays recorded.
