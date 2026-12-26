# Changelog

Versions follow [semantic versioning](https://semver.org). Below `1.0.0` the
interfaces may change; when they do, it is said here.

Rules carry their own versions, independently of this file. See
[docs/CHANGE-POLICY.md](docs/CHANGE-POLICY.md).

---

## Unreleased

Work merged after `1.0.0b11` is recorded here and is not published, not
documented on the site as runnable, and not `tested_with` anything until it
ships in a release of its own.

### Added

- **A `customization` profile**, selecting `SPO-SCRIPT-001`, the one rule that
  reads what `collect customization` records. With it there are ten packaged
  profiles, and every slice that produces findings is paired with a profile
  that reads its evidence.

### Fixed

- **The line a collection ends with could not be run as printed.** It said
  `m365g evaluate --profile profiles/<name>.yaml`, a path that resolves from
  no installed copy and not from the root of the engine's own checkout, and
  `evaluate` refuses a profile it cannot resolve with exit 2. It now names the
  packaged profile, `--profile ownership`, and a test runs the printed line.
  A view that kept nothing named the temporary directory its evidence was
  written to, which is gone when the command returns; it now names
  `--evidence DIRECTORY`, the directory `--evidence-out` would keep. A
  collection that no rule reads (`agents`, `applications`, `groups`, `guests`,
  `service-principals`, `brand-center`, `sites-guests`, `hubs`, `licensing`)
  was told to evaluate against every rule. It now says what does read it.
- **Two slices were paired with every rule.** `classification` and
  `customization` named the default profile, so one classification document
  returned four answers and twelve `unknown` results from rules that never
  read it, and one customization document returned one answer and fifteen.
  The collection manifest's `slice.profile`, "the rule profile that consumes
  this evidence", said `default` for both. They are now paired with
  `classification` and `customization`, and a test forbids the cause: every
  rule a slice's profile selects, if it applies to that slice's evidence, must
  answer on at least one shape the slice produces.
- **The product coverage matrix counted a collector under domains it does not
  feed.** `tools/coverage.py` joined slices to domains through their paired
  profile, so every slice paired with `default` was a collector for every
  domain: the Activity row listed six collector modes, five of which no
  activity rule reads. It now joins through the capability manifest's
  `consumed_by`, which is established by running the rules against each
  slice's own shapes, and every SharePoint domain lists the modes that feed
  it: one each, and three for sharing and for sites and storage.
- **The read-only floor was two lists, and the gate held the shorter one.** The
  release gate refused seven verbs, and the test fifteen, and both only on
  PnP, Graph and SPO commands. An Exchange or Teams collector could therefore
  have called `Set-Mailbox` or `Grant-CsTeamsMeetingPolicy` and passed both.
  Nothing checked the method of a REST call either. Both now read one list,
  `tools/read-only-surface.json`: forty verbs, refused on every surface. The
  four local commands the collectors use (`New-Item`, `Remove-Item`,
  `Set-Content`, `Set-StrictMode`) are named in it with what each touches on
  this machine, and every REST call must name `-Method GET`. No collector
  changed: all 20 files already passed the stricter floor.
- **A refused tenant read was recorded as a read the run never made.** The
  customization mode caught a failed `Get-PnPTenantSite`, dropped its error
  and declared the facet completed. `custom_script_denied` then said the run
  "did not make" a read that the tenant had refused, and SPO-SCRIPT-001 met an
  absence where there was a denial. The activity mode kept the refusal's
  message but lost its state, so the same denial was `missing` there. Both
  modes now pass on the read's error record. The facts keep the failure's
  state (`permission-denied` for a refusal), and the coverage makes the facet
  `partial`, with the read's message. A read the run did not make still says
  so. SPO-SCRIPT-001's `unknown` message now covers both cases, and its version
  stays, because correcting wording does not change it
  (`docs/CHANGE-POLICY.md`). The reference bundle was regenerated for that
  message.
- **A gap many evidence documents share was said once per document.** A
  delegated enumeration of 53 sites wrote 53 documents with the same gap, and
  the collection's account, the run's summary and the collector's own output
  each printed the same sentence 53 times, with a different file name in front
  of it. That was observed against a tenant on 2026-12-26. A gap is now said
  once per reason, with how many of the documents it is in, and a gap in one
  document still names it. Nothing is lost: every document carries its own
  coverage, and the manifest names every document it wrote.
- **`governance exceptions` told an approval of a later rule version that it
  was of the earlier one.** The reason given for `rule-version-moved` said the
  approval was of the earlier meaning, whichever way the version had moved, so
  an older assessment reviewed against a current register read the opposite of
  what had happened. It names both versions and claims no direction. Observed
  in the same tenant test, and the disposition was right both times.
- **No usage line could be pasted back into a shell.** Every command's usage
  read `usage: m365g [--version] COMMAND ... list-rules`, because the overview's
  usage became each command's name. Each reads `usage: m365g list-rules` now,
  nested commands included. A mistake under a grouped read, such as `m365g spo
  site list --period D1`, is reported under that name and not as one of `m365g
  [--version] COMMAND ... collect`, as other grouped commands already were.
- **Seven help texts did not name the manual**, which every `--help` is meant
  to: `collector list`, `describe` and `test`, `connection list`, `use` and
  `remove`, and the list of reads `collect --help` prints. They do now, and a
  test walks every parser, nested ones included.
- **`collector test` said it was a dry run.** It holds a collector's packaged
  fixtures to the evidence contract; what a read would run is `collect SLICE
  --dry-run`. Its help says so now. The CLI guide and the command's own account
  said every fixture it names is `synthetic`, and eight in the register are
  `sanitized-observation`, taken from a tenant read and stripped of it; both
  say so.

### Changed

- **The proof registry holds the delegated run of 2026-12-26 for three
  SharePoint collectors**: `sites`, `sites-sharing` and `tenant-sharing`, read
  by 1.0.0b11 on PnP.PowerShell 3.5.0. The sharing rules were evaluated over
  `sites-sharing` for the first time, and `SPO-SHARE-001` reached both its
  passing and its failing branch. The two organisation-wide rules were decided
  over a delegated read for the first time. `SPO-SHARE-002` answered `unknown`
  on the one site whose sharing allows Anyone links, because that site follows
  the organisation's default link and evidence is composed by resource. The
  record says so.

### Carried debt

Expansion of the command line was suspended on 2026-12-26 by the owner's
instruction, with this branch committed and nothing released. What is open,
so the work resumes from the record and not from memory:

- **Defects found by running the command line on 2026-12-26.** With no
  PowerShell 7, `run` plans Graph collections that it then refuses. The
  `contracts` help says "samples", and five 1.0.0b11 contracts have no C#
  model. `setup`'s request to an administrator still says SharePoint answers
  only under `AllSites.FullControl`. The forwarding, licensing and Graph-token
  runs demand an identity they then do not use. A missing `--tenant-url` is
  refused with the sharing slice's reason for every slice that needs the admin
  centre. The collection manifest records `identity.client_id` for a client id
  that did not sign in, where the evidence documents no longer do (Exchange,
  licensing). `graph.py`'s `_needs` points at a "Permissions line" that
  `--help` no longer prints. About 70 messages print a count before a fixed
  plural: `1 sites were in the evidence more than once`, and
  `1 evidence documents in 0.3s.` after every collection of one site.
  `allow_abbrev` lets `--out` be read as `--output`, and fixing it changes
  behaviour.
- **The gate's refusal of skipped tests cannot fire.** `-q` on its command
  line and `-q` in `addopts` make pytest print no count line, and the check
  reads the count line. On 2026-12-26 the suite skipped 20 tests on the
  machine that ran the gate, and the gate passed. One runs only where
  PowerShell is absent (`tests/test_commands.py:1716`). Nineteen session tests
  need protected storage, which the `env -u DBUS_SESSION_BUS_ADDRESS` those
  runs use removes. The check should read the `SKIPPED` lines `-ra` prints,
  and the first test should simulate PowerShell's absence rather than depend
  on it.
- **Stale text.** `connecting.py`'s docstring ("not a contract"),
  `CONTRIBUTING.md` (nine steps, and a path to SPO-SITE-001 that no longer
  exists), the opening of `docs/ARCHITECTURE.md`, the header of
  `Get-SpoEvidence.ps1`, a comment in `tests/test_commands.py`, and about 44
  hand-written fixtures that claim `AllSites.Read`.
- **Consolidation the command inventory of 2026-12-26 named.** The five
  meanings of `--out`, the format sets, the forms of an evidence and an
  assessment path, the forms of a connection name, `--rules` beside `--root`,
  options that are accepted and ignored, verbs and nouns used two ways, help
  with no example, `--where` and `--sort` on `collect` alone, three ways to
  exit 1, and the tables of `docs/CLI.md` against the parser.
- **Decisions this repository cannot take alone.** The licensing proof record
  says two things about usage. `SPO-SHARE-002` answers `unknown` for a site
  that follows the organisation's default link, and answering it needs
  composition across resources. `--fail-on unresolved` cannot exit 0 over a
  tenant-wide or licensing collection. A refusal is `unknown` with its state in
  `evidence_used`, not an outcome of its own. The collection manifest's
  `slice.profile` says `default` for slices no rule reads, and saying
  otherwise changes the collection contract.
- **What the site mirrors when these changes are released.** The manual pages
  that quote the line a collection ends with, the count of shipped profiles,
  the description of the read-only check, the coverage matrix, and every
  example output with a count of one.

## 1.0.0b11 — 2026-12-26

A review of the failures an organisation has accepted, what each kind of
sign-in needs for every collection, and the defects found by running the
command line against its own fixtures, contracts and records. Four paths
refuse with exit 2 where they exited as a result, and `--fail-on unresolved`
exits 1 for what was asked for and not read. No collection was run against a
tenant for this release and the proof registry gained no record:
where a record said more about a sign-in than its run kept, it says less now,
and every read named as proved was read on the dates its record gives.

### Added

- **`m365g governance exceptions --assessment FILE --register FILE`: which
  failures an organisation has accepted, until when, and on what record.** It
  reads a verified assessment and a register of exceptions, and says which
  failures an exception in force covers, which it does not and why, and what
  each exception turned out to cover. An exception never changes an outcome:
  an excepted failure is still a failure, and the assessment is not touched.
  It covers a failure and only a failure, so `unknown` is never excepted. It
  is matched on the rule, the rule version it was approved against and the
  resource, exactly, with no patterns. Every exception expires. The review is
  measured at the assessment's own time unless `--at` names another moment,
  never at the clock, so the same two files always give the same review. It
  reaches no tenant. Exit 0 when every failure is covered, 1 when one is not,
  2 on a refusal.
- **Two contracts for it, `exception-register/1.0.0` and
  `exception-review/1.0.0`**, published with the engine's other schemas
  (`m365g engine contracts`). A register is refused, never repaired: a broken
  contract, a duplicate id, two exceptions for one failure, an expiry that is
  not after the approval, or a date YAML would convert.
- **The schemas behind `inspection/1.0.0` and `command-reference/1.0.0`.**
  Both documents declared those contracts from the release that introduced
  them, and no schema held either. Both are now published and enforced: every
  inspection the tests build is validated, and `inspect-diff` holds each file
  to the contract before comparing.
- **`m365g rule show` names what acquires the evidence a rule decides from**:
  the collector, what it reads and the permissions recorded for it, rendered
  from the collector catalogue by the same lines `collector describe` prints,
  so the two cannot disagree.
- **What each kind of sign-in needs, per collection: `collector.access`, and
  capability manifest `1.6.0`.** A collection is run by a person signing in or
  by an application holding a certificate, and the two need different things:
  delegated permissions and, where a source names one, a role, or application
  permissions and, for Exchange Online, a role group. Every collection now
  carries one cell for each, read from `data/access.json`, with the permission
  named on its resource (SharePoint and Microsoft Graph publish permissions
  under the same names), the roles that are enough, the Microsoft or PnP pages
  that say so, what they leave open, and the application a person signs in
  through. A cell is `documented`, `partly-documented`, `not-established` or
  `not-supported`, and the record is refused, never published, when a cell
  breaks that vocabulary. The runs of each kind come from the proof registry,
  and a run taken without authorization for its connection step says so there.
  No record of a run that read names every grant and the role its sign-in held,
  so a run says the reads completed under that sign-in and never that it held
  what the cell lists. PnP PowerShell's declarations count as documented and
  its permission tool's inferences do not, both read at `v3.5.0`. `1.5.0` is
  archived unchanged and both digests are in the ledger.
- **The run plan names the cell for the sign-in that run makes**, as a person
  or as the application, and both for a Graph token handed in through the
  environment, whose kind the engine cannot know. A run reads a collection the
  engine reads from Microsoft Graph itself only with that token or as the
  application, and the plan never says a person signs in for one; `licensing`
  reads Graph through its own PowerShell module and signs a person in like the
  other PowerShell collections. `collector describe`, `rule show` and the help
  of each grouped read print both cells, and `collector describe` their runs,
  the sources and what they leave open. The capability map has a column for
  each.

### Changed

These change an exit code a pipeline may read. The meaning of the codes is
frozen as 0 a result, 1 a negative result, 2 a refusal, and each of these
paths was a refusal that exited as a result.

- **A refused migration verification exits 2.** It exited 1, which is what a
  verification that found something exits with, so a pipeline was told a move
  had findings when no record was made.
- **A profile nobody can resolve exits 2**, before anything is planned. It
  exited 1.
- **`governance diff` refuses a pair given in the wrong order**, with exit 2.
  The order is read from the moment each assessment says it was made, never
  from the order of the arguments: given backwards, a fix read as a
  regression and `--fail-on-regression` stopped a pipeline for a tenant
  getting better.
- **`governance inspect-diff` refuses a file that is not an inspection**, or
  is a comparison fed back in as a side, with exit 2.
- **`--fail-on unresolved` exits 1 for what was asked for and not read.** It
  counted rule results and nothing else, so a refused area that left no
  resource for a rule to run on exited 0: the packaged conditional access
  refusal printed `0 rules evaluated` and `Not collected`, and a pipeline was
  told nothing was unresolved. An area an evidence document records as
  requested and unavailable is unresolved now, and so is a collection `run`
  needed and could not make or that ended in part. The gate names each on
  stderr. `--fail-on fail` asks a narrower question and is unchanged.
- **`--fail-on` has one vocabulary.** `run` called the setting that never
  fails `nothing` and `evaluate` called it `never`. Both commands accept both
  words, so no pipeline written with either breaks.

This one changes no exit code.

- **The engine is checked against PnP.PowerShell 3.5.0**, the latest stable
  release, which setup already installs. The source register reads its
  licence, contribution terms and documentation at `v3.5.0`; the licence is
  unchanged, MIT and byte for byte the text of `v3.4.1`. The properties of
  the four types the collectors name in `-Includes` were read again from its
  assemblies: 3.5.0 adds `CopilotSearchOptOut` to a site,
  `ExtendedSharePointPermissionOfflineDaysForLibrary` to a list and
  `DefaultMainLinkScope` to the admin centre's record of a site, removes
  none, and every property a collector includes is still there. The source
  baseline, read again at 3.5.0, shows nothing a collector calls or passes
  moved, and continuous integration now installs 3.5.0, where it installed
  3.3.0, so it checks the surface the baseline records. No collector has run
  against a tenant on 3.5.0 yet.

### Fixed

- **A group whose membership is hidden had its members counted as observed.**
  Microsoft Graph lists the members of such a group only with
  `Member.Read.Hidden`, which the collector does not ask for, and the access
  record already said that what such a read returns is not established. Its
  member counts are `partial` now, the number returned and never the number,
  unless an application holding `Member.Read.Hidden` read them: a person
  holding it is shown members only where they may see them. The coverage says
  how many groups that is. The one run on record did not record whether any
  group it read was one.
- **The README linked three pages by a relative path**, which resolves on
  GitHub and not on PyPI, where the README is the project page: the page of
  1.0.0b10 carries all three. They are absolute now, and a test refuses a
  relative link or image. The page also said SharePoint answers its
  permission reads only under `AllSites.FullControl`, which no record holds:
  it says that SharePoint's admin reads are documented only under it, and
  that a sign-in holding `AllSites.Read` was refused the list of sites.
- **The CLI guide named five of the six Microsoft Graph collections** where it
  says how they sign in: `service-principals` arrived after the sentence was
  written. It names all six now, says that `collect` may sign a person in for
  them and a `run` never does, and a test holds the list to the catalogue.
- **`capabilities --questions --format json` declared the capability
  manifest's contract.** A document of its shape lacks five of the seven
  fields the manifest requires and carries one it forbids, so a consumer that
  validated it against what it declared found six errors. It declares
  `capability-questions/1.0.0` now, a schema written from the code that
  produces it, whose live validation state and evidence paths are the
  manifest's own definitions. It is in the ledger and travels in the contract
  bundle, a test holds what the command prints to it, and the help of
  `--format` says which contract each form is. A consumer that read the
  document by its fields sees no other change.
- **`collector list` says what a collector in a middle state has done.** It
  keyed its sentences on the proof registry's spelling, `negative_only` and
  `provider_only`, and the manifest publishes `negative-only` and
  `provider-only`, so such a collector would have printed its bare state and
  been counted as verified and as having read a directory for part of what it
  covers. Its sentence for `negative-only` said a directory had refused it,
  which is not what `docs/LIVE-VALIDATION.md` says the state means. Both are
  said in that document's terms now, `tenant_verified` is true only for
  `partial` and `full`, and the count names each state. No collector is in
  either state today, so no listing changes.
- **No SharePoint collection is published as needing `Sites.Read.All` for
  either kind of sign-in.** Seven declared it as their one list. PnP declares
  it only among an application's alternatives, for every read of one of the
  seven (`permissions`), for some reads of three (`classification`,
  `modernity`, `customization`) and for none of the other three (`agents`,
  `spfx`, `owners`), and nobody signing in was ever asked for it. An
  application holding it alone was not refused the reads of six of them,
  which is not reading them: it returned no administrator for a site whose
  administrator a person's sign-in saw in the same minute. Each cell now
  names what a source establishes for its kind, and `not-established` where
  none does.
- **The single `permissions` list keeps its `1.5.0` meaning**, least privilege
  as a source establishes it. It names permissions only where every kind of
  sign-in the engine makes for the collection is documented with the same
  ones, which holds for `applications`, `service-principals`, `groups`,
  `conditional-access` and `licensing`, and says `not-established` everywhere
  else, where it named `User.Read.All` for `guests`, four permissions for
  `tenant-governance`, `Exchange.ManageAsApp` for `forwarding` and one
  person's and one application's permission merged for the SharePoint
  collections: no sign-in holds those lists. The command reference reads it
  unchanged. The readiness table counts a rule's least privilege as
  established only for a kind of sign-in under which every read it rests on
  is documented: 26 of 39, down from 30.

- **The tenant gate counted a rule as run against a tenant when only its
  collector had been.** It read proof from the collector, so a rule added to a
  collector after the run that proved it would have passed on that run, and
  `tools/rule-readiness.py` would have reported it as run against a tenant,
  which it never was. A proof record whose assessment is proven now names the
  rules it concluded, a record that names none is reported as incoherent, and
  a rule is tenant-proven only where a record names it. The records made before
  the field existed name the rules that fed their collector at the commit that
  recorded the run, established from the repository's history, and where a
  record counts the rules it concluded the count is the same. No released rule
  was counted that way: each was concluded by a run of its own. A record names
  a rule by its identifier and not its version, so `ENTRA-METHOD-003` and
  `ENTRA-ROLE-003`, whose conditions change in v2.0 below, are counted by the
  runs that concluded v1.0. The product path reported beside the gate is read
  the same way: a rule crossed the bundle and a consumer only where the record
  that names it says its run did.
- **`m365g contracts --out` deleted folders it had not written.** It removed
  `schemas/` and `csharp/` under the directory it was given before writing,
  whatever they held, so naming a project's own root deleted two of its
  folders. It now replaces a bundle an earlier run wrote, removing only the
  files that run's manifest lists, and exits 2 without touching anything when
  a `manifest.json`, `schemas/` or `csharp/` is there that no bundle manifest
  accounts for, when it would overwrite a file that manifest does not list, or
  when the manifest names a path outside the two folders the command writes.
- **`m365g diff --fail-on-regression` stopped a pipeline without saying why.**
  It exited 1 when a result left `pass` and named none, so a pipeline log said
  only that something regressed. Each result that left `pass` is now named on
  standard error with its rule, its resource and both outcomes, and the report
  on standard output is the same with the flag as without it.
- **`m365g stats` named no resource.** It printed `resource <unknown>` for
  every evidence document written since 3.0.0, which names a resource by its
  workload, type and `native_id` rather than `id`. It prints the `native_id`
  and the workload now, and an archived 1.x or 2.x document is still named by
  its `id`.
- **`m365g collector describe` printed every run's limits as the proof's.**
  It merged the limits of every recorded run under one heading, so a limit an
  early run wrote, which a later run discharged, read as a limit of the proof
  that stands: Conditional Access said its path was still unproved beside the
  run that proved it. Each run's limits are printed under that run's date and
  the stage it reached, newest first. It also printed no collector's second
  surface, although every one records it: what the same facts could be read
  from, whether the two were compared, and what a comparison found, such as the
  one site in five that disagreed in the dangerous direction. Both are printed
  now, in the capability map's words, and the JSON adds them as `runs` and
  `validation` beside the fields it had.
- **The Brand Center domain said this engine could not read it.** Its
  collector took the default domain, SharePoint, so `m365g capabilities
  --domains` and the capability manifest listed Brand Center and organisation
  assets as `not-started`, with no acquisition surface, beside a collector that
  had read a directory. The collector is filed under its own domain now, and
  `collector list` groups it there. The domain says what it withholds and why,
  in the words of the exception the collector already recorded, and its
  description of what acquisition needs no longer says the publishing boundary
  has no read: the collector reads the CDN origins and policies its assets are
  published through.
- **`m365g doctor` did not check the module the Exchange collector needs.**
  The forwarding collector checks for `ExchangeOnlineManagement` and records
  its absence as evidence, so a clean machine learnt what to install from a
  run. `doctor` names it now with the command that installs it, as it does for
  the SharePoint and licensing modules, and a test holds every module a
  packaged collector imports or checks for to one `doctor` checks.
- **A run that named the application's certificate would have signed a
  person in for licensing.** The licensing collector takes no certificate
  file, so the certificate was left out of its arguments, and a collector given
  none opens a sign-in for a person: a run meant to read as the application
  would have read licensing with somebody's permissions and filed it as
  delegated. `collect licensing` with `--certificate-path` now exits 2 and
  names the command that collects it as a person, and a `run` with a
  certificate lists `licensing` as not run, with the reason, beside the
  collections it does attempt.
- **A PowerShell collection's dry run did not say who would sign in, and
  needed PowerShell to say anything.** `collect --dry-run` printed the command
  it would start and nothing about the identity, which those arguments decide
  for somebody who knows which of them do, while the Graph dry run names it.
  It now ends with the identity: a delegated sign-in, by device code where
  `--device-login` says so, through the registration `--client-id` names, or,
  for Exchange and licensing, whose collectors hand their module no
  application, through the module's own, with `--client-id` said to be unused;
  or an application-only sign-in from the certificate named, for the
  application and the directory named. It was also refused on a machine
  without PowerShell, although it starts no process; it now prints the command
  and the identity, says why it would not run here, and exits 2, as the run
  would.
- **Licensing asked a person for `Organization.Read.All` on every run**, a
  broader grant than any read the run makes needs. Microsoft documents
  `LicenseAssignment.Read.All` as the least privileged permission for the
  subscribed SKUs, and `Organization.Read.All` as the least only for
  `/directory/subscriptions`, which the collector reads with
  `-IncludeSubscriptions` alone and this engine never asks for. A delegated
  licensing sign-in now asks for `LicenseAssignment.Read.All`, `User.Read.All`,
  `Reports.Read.All` and `ReportSettings.Read.All`, and adds
  `Organization.Read.All` only when the subscriptions are read; the declared
  permissions, the capability map and the command reference say the same, and
  a test reads the scopes from the collector and holds the declaration to
  them. The one licensing run on record, a person's sign-in on 2026-08-22,
  was made while the collector asked for the earlier list, and what the
  sign-in held was not recorded; no run has asked for this one.
- **The proof registry said ten August SharePoint runs signed in as an
  application.** The records migrated from the collector live matrix gave the
  runs of 2026-08-08, 2026-08-10 and 2026-08-17 an application sign-in, nine of
  them with a certificate. The matrix recorded browser prompts and a device
  login and never a certificate, the sandbox records of those runs say a person
  signed in, and the SharePoint collector could not take a certificate until
  2026-08-18. Each record now carries the sign-in its source records, with the
  value it replaced and why, and a test holds every PnP record before that date
  to a delegated sign-in. The spfx record of 2026-08-08 also says that its `403`
  came from `Get-PnPEntraIDAppPermission`, a read the sandbox validation made
  and the collector never did; the 2026-11-11 run decides that collector's
  state, so no published state changes. The live matrix no longer lists that
  refusal as the collector's, and the spfx live note, which said a site
  catalog had been observed, says what the records hold: a tenant catalog,
  and no site catalog.
- **The proof registry said the August licensing run signed in as an
  application, with a certificate.** The record of 2026-08-22 was migrated
  from the collector live matrix the same way, and the row it transcribes
  names no sign-in. The two observations of that collector from the evening
  before record a person's sign-in with no client identifier, which the
  collector wrote only when it was given no certificate thumbprint, and the
  collector then said it had never been run with one. The record now carries
  a person's sign-in, with the value it replaced and why, and a test holds it
  to those observations. The grant and the role that sign-in held were not
  recorded, and are not inferred.
- **Five SharePoint collections declared reads they do not make, or left out
  reads they do.** `sharing` named `Get-PnPWeb` and `Get-PnPSite` and reads
  only the admin centre's record of the site; `customization` left out that
  same record, `Get-PnPTenantSite -Identity`, which it reads for
  `DenyAddAndCustomizePages`; `spfx` left out `Get-PnPWeb`; and `sites-owners`
  and `sites-guests` left out `Get-PnPTenantId -TenantUrl`, which checks the
  directory each site address belongs to. The catalogue, the capability map,
  the command reference and the rule readiness report name what each mode
  calls, and a test reads every SharePoint mode, through the module functions
  it calls, and holds the declaration to it.
- **A Graph read would have sent its token to another host.** The reader
  follows `@odata.nextLink` verbatim, as Microsoft documents, and checked no
  host, so a link naming another one would have been handed the bearer token;
  and `urllib` copies every header, the token among them, onto a redirect to
  any host. Both are now followed only to the host the token was issued for.
  A link or redirect elsewhere stops the read, keeps what was read before it,
  and says why.
- **A busy service was a refusal.** Only `429` was retried. `503` is retried
  too, as Microsoft's guidance for Graph says, and `504`, since a GET is safe
  to repeat. `Retry-After` is read as seconds or as an HTTP date, and without
  one the wait grows from one second to two and four instead of staying at
  one.
- **A report named only the first reader of a resource.** Documents that
  describe one resource are composed into one run, which keeps the first
  document's provenance. Every report disclosed identity from it alone, so a
  site whose owners came from an application read was reported as what one
  person can see, and the other file order said the reverse. Reports now
  disclose the identity of every document that supplied a fact, as the run's
  attribution records it. A report of a composed run also says how many
  documents it came from and names each one.
- **Exchange and licensing evidence was filed under the address it was given.**
  Both collectors take a host, and the engine passed the raw `--tenant-url`,
  so `https://contoso-admin.sharepoint.com` became the host and native id of
  every Exchange and licensing document. The SharePoint and Graph collections
  record `contoso.sharepoint.com` for the same tenant. Both now receive the
  tenant's host, derived by the same documented mapping. The product's own
  Exchange and licensing fixtures were filed under `<tenant>.onmicrosoft.com`,
  which no collector writes, and carry the tenant's host now too; the suite
  holds them to the evidence schema, which it had never done.
- **An Exchange Online application sign-in named the wrong organisation.** It
  passed the SharePoint address as `-Organization`, which Microsoft documents
  as taking only the organisation's primary `.onmicrosoft.com` domain. It now
  passes `--tenant-id`, and a value that is not that domain is refused before
  any process starts: `collect forwarding` exits 2, and the plan of `run`
  shows forwarding as not attempted and attempts the rest.
- **An assessment folded a second tenant's evidence into the first.** When
  some documents carried a directory identity and another carried none at a
  different host, the assessment accepted all of them and recorded whichever
  host sorted first. A document without the identity is now one tenant with
  the rest only if its host is a host the identity was read at; otherwise the
  assessment is refused, naming both. Evidence from before this version filed
  Exchange and licensing documents under the address it was given, so a mix
  of those and Graph evidence is refused until they are collected again.
- **Every PowerShell document claimed the grant `AllSites.Read`.** The scope
  was a constant in the shared evidence module. Exchange and licensing
  documents claimed a SharePoint grant neither collector asks for, a SharePoint
  run holding `Sites.FullControl.All` claimed the narrower one, and Exchange
  documents also named SharePoint Online as their source. A document now
  records the grants its session reports: the SharePoint token's `scp` or
  `roles` claims, or the Graph session's own scopes. A grant nobody read is
  `not-established`, and never `[]`, which says the session held none; Exchange
  Online exposes no grant, so its documents say `not-established`. Exchange
  documents name Exchange Online. A client id is recorded only when the
  collector signed in as that application, or when the session reports it. An
  interactive Exchange or licensing sign-in uses the module's own registration,
  and the id it had been given was recorded anyway.
- **`governance run --profile NAME` planned every collector.** It read the
  name as a path, did not find it, and planned the whole collection for a
  selection of two rules. The plan now resolves the profile the way the
  evaluation does.
- **The dry run of four Graph collections ended in a traceback.** `entra guest
  list`, `entra group list`, `entra app list` and `entra serviceprincipal list`
  failed with an AttributeError, and the tenant governance plan left out the
  read made once per Global Administrator. Each Graph collector now declares
  every request it makes, the dry run prints it, and a test holds the plan to
  what a stand-in service was asked, in both directions.
- **A run with no Graph token said this engine never acquires one**, while
  the same run mints one from the application registration's certificate and
  `collect` signs in as a person. It names the two routes a run has.
- **A bundle gave each run the other services' tenant documents.** Evidence
  was matched to runs on the native id alone, and every service names its
  tenant-level documents by the tenant's host. Runs are composed on workload,
  type and native id, and the bundle now matches on the same identity.
- **One site could be two rows in an inspection.** Sites were joined on the
  exact string each document carried, and SharePoint addresses a site
  case-insensitively. They are joined on their address, lowercased and
  without a trailing slash. A document is also counted once, so an inspection
  over two files no longer says it was made from three.
- **A fact of an unexpected shape could take a whole inspection down.** A
  credential entry that was not an object, an owners count written as text or
  a policy condition that was not an object raised. Each is now read as
  `[invalid]` or as a row that says it could not be read, never as a site
  with too few administrators or a policy naming every user.
- **The collector live matrix hid four rows.** Its test compared each status
  by substring, and `live-validated` is inside `not live-validated`, so three
  collectors read on 2026-08-24 were listed as never having read a tenant.
  The status is compared exactly, and the rules column is held to the rules
  each collector feeds.
- **The README told readers of 1.0.0b7 to 1.0.0b10 to install 1.0.0b6.** The
  README is the project page on PyPI, frozen with each upload. A test now
  holds every pinned install command and the status line to the version in
  `pyproject.toml`.
- **`m365g rule show` broke words and ran paragraphs together.** It wrapped
  at hyphens, so a word such as `SPO-SHARE-002` or `cross-tenant` was shown
  in two pieces, and it would have cut a word wider than the line where the
  line ended. It looked for paragraphs separated by a blank line, which a
  folded YAML string never contains, so every rule written in paragraphs was
  shown as one. Every word now stays whole, a word wider than the line stands
  on a line of its own, and each paragraph is shown as its own. A test holds
  every rule in the catalogue to both.
- **The packaged tenant-governance fixtures described a collector that no
  longer exists.** When the collector began reading the authentication methods
  policy, the generator that writes these fixtures stopped running, and the
  fixtures written by hand beside it recorded one or two areas where every
  collection records three. The generator writes all of them now, and the
  suite fails when what any generator writes differs from what is committed.
- **`ENTRA-METHOD-003` could not fail on a tenant.** It compared the
  authentication methods policy's migration state with `premigration`, the
  spelling of the property's reference page. The service sends the member its
  schema declares, `preMigration`, as Microsoft's example response shows, so a
  tenant still governed by the legacy MFA and SSPR policies passed. The rule
  compares `preMigration` and moves to v2.0. `tools/graph-schema-check.py`, which
  the release check runs, now also puts every string a Graph rule compares with
  an enumerated property to the members the service's schema declares, and names
  the rules it cannot check because they compare a fact the collector derived.
- **`tenant-governance` never asked for the scope its principal reads need.**
  It reads each Global Administrator's `onPremisesSyncEnabled`, which takes
  `User.Read.All` (a basic profile does not carry it), and declared three other
  scopes. A delegated sign-in requests the scopes a collector declares and no
  others, so it never asked for this one. The collector declares it now, the
  dry run, `collector describe` and the capability map say so, and a test holds
  every Graph collector to asking for each scope its own reads need. The
  packaged fixtures recorded an identity holding two scopes, one that could not
  have made those reads, and record the four now.
- **Three refusals did not say what the refused read needs.** The role
  assignments and the authentication methods policy that `tenant-governance`
  reads, and the Security Defaults policy that `conditional-access` reads, had
  no least privilege recorded, so a refusal of any of them sent its operator to
  `--help`. Each refusal names its scope now, with the directory role its
  reference names. The Security Defaults reference names none, and the refusal
  says so rather than borrowing a role. A test holds every request a Graph
  collector plans to a recorded least privilege.
- **A refused read of the directory's own policies hid the rules over it.**
  When `tenant-governance` was refused the authorization policy, the
  authentication methods policy or the Global Administrator assignments, it
  filed the refusal under the tenant, and a rule is evaluated only against
  documents of its own resource type. So every rule over the refused area did
  not run, rather than answering `unknown`, and a report over the collection
  counted no rule unknown. Each refusal is now filed as the resource it is
  about: the rules over it answer `unknown`, and a comparison with a run that
  read it compares one resource. The packaged refused fixtures already showed
  that shape, written by hand, which is why no test noticed; the generator
  writes them now. A refused Conditional Access read is still a fact about the
  tenant, because its policies are a population and a refusal names none of
  them.
- **`ENTRA-ROLE-003` concluded about accounts nobody read.** The collector
  reads each Global Administrator once to learn where the account originates,
  and a principal whose read was refused was counted nowhere. One refused read
  beside synchronised accounts made the cloud-only count an exact zero, and the
  rule failed, saying every administrator is synchronised; every read refused
  made a tenant with no user administrators, and the rule was not applicable.
  A refused principal is now counted as not read, the area is recorded as read
  in part with the scope reading them needs, and every count it could change
  is published as a lower bound, as are the origin counts when a user's
  `onPremisesSyncEnabled` was not returned. The rule moves to v2.0 and fails
  on a cloud-only count below one rather than equal to zero, so one cloud-only
  account that was read still passes, and with none read it answers
  `unknown`. The assignments the other two role rules count were read whole,
  and those rules still decide.
- **A report over a run set never said what was not read.** Each document
  records the areas it asked for and could not read, and the report of a
  single run lists them. The report of a run set did not, and it is what
  `governance run` prints, what `evidence evaluate` prints for a directory and
  what `governance report` prints for a run set or an assessment. A collection
  whose authorization policy was refused read as three resources and a table
  of results, the refusal on none of its lines, and a site whose owners were
  read in part showed only one rule's `unknown`. It now has a
  `Not collected` section, in Markdown and in HTML, that gives each area once
  with its state and reason and names the resources whose evidence records
  it, told apart by identity, up to five and counted beyond that.
- **A setting Graph did not name passed the rule over it.** Microsoft Graph
  answers `unknownFutureValue` for a member added to an evolvable enumeration
  after the ones a request asks for. The collectors copied it as an observed
  value, and `ENTRA-AUTH-001` and `ENTRA-METHOD-003` compare their setting
  with the one member they fail on, so a value equal to no member passed: a
  tenant whose guest invitations or migration state nobody read was reported
  as fine. A property that answers with the sentinel, alone, in a collection
  or in a flags string, is now recorded as read in part, with what arrived
  kept in `raw`, and the rule over it answers `unknown`. Later members are
  still not asked for with `Prefer: include-unknown-enum-members`: no rule
  here was written against one, so receiving its name would only move the
  same pass to it.

## 1.0.0b10 — 2026-11-12

The command line by service, a session that is kept, composed scenarios, and
every rule run against a tenant. `m365g` is the command; `m365-governance`
keeps working and the earlier command names keep their behaviour. Every read
named below as proved was read from one directory on the dates given, and
each record in the proof registry says what that read did not cover.

### Added

- **`m365g teams team list`.** The teams of the directory, which are the
  Microsoft 365 groups provisioned as teams: the groups read shown through a
  filter, and no second call to anything.

- **`--where COLUMN=VALUE` and `--sort COLUMN` on every read.** A view can be
  narrowed to the resources whose column prints a value, and ordered by a
  column, with numbers before text. A refusal is found by its state in
  brackets, such as `--where site_guests.guests=[permission-denied]`, so a
  filter for a value never matches something that was not observed. A filter
  chooses what is shown and never what is read or kept, the command says how
  many resources were left out, and a column nobody has is a refusal instead
  of an empty view.

- **`m365g collector list`, `describe NAME` and `test NAME`.** What this
  engine can collect, with the command that runs each collector, what it
  reads, the permissions recorded for it, the rules it feeds, whether it has
  read a directory, and what its proof did not cover, read from the
  collectors' own declarations and the proof registry. `test` is a contract
  test: it holds the collector's packaged fixtures to the evidence contract,
  names each with its origin, and prints whether a directory has answered the
  collector on a separate line taken from the proof registry, so a pass is
  never read as a tenant having been read. None of the three reaches a tenant.

- **`m365g entra serviceprincipal list`, and the `service-principals`
  collection behind it.** Every service principal with whether it is enabled,
  whether the application behind it belongs to this directory (decided from
  two identifiers, never from a name) and when its own credentials end. The
  same rule as applications: nothing that is or belongs to a secret is
  written. Needs `Application.Read.All`. Proved against a tenant on
  2026-11-12.
- **The application exposure inspection joins registrations to service
  principals** on the application identifier both carry: each registration
  says whether it can sign in to this directory, and the service principals
  with no registration here are counted by whose application they are.

- **`m365g spo site guests`, and the `sites-guests` collection behind it.**
  Which guest accounts each enumerated site has met, read from the site's own
  list of users and kept as directory object identifiers only: no login name,
  display name or mail address is written. A guest with no directory account
  is counted apart. A site that refuses its list gets a document saying so.
  Proved against a tenant on 2026-11-12.
- **The external-access inspection joins guests to sites.** With that
  collection in the evidence each site shows how many guests it has met, and
  the inspection compares the accounts the sites have met with the guests the
  directory lists, on the object identifier both carry. It calls the relation
  met and never access, and says what an account met by a site and not listed
  as a guest may be without deciding which.

- **`m365g governance inspect-diff BEFORE AFTER`: what changed between two
  inspections.** Rows that entered the evidence, rows that left it and rows
  whose values differ, column by column. Only the same scenario with the same
  parameters is compared; anything else is refused, because a threshold that
  moved is not a change in the tenant. A row that left is reported as having
  left the evidence, never as a resource that was deleted.

- **`m365g entra group list`, and the `groups` collection behind it.
  Proved against a tenant on 2026-11-12.** Every Microsoft 365
  group with how many owners and members it has, by kind: only identifiers are
  asked for and none is written. Owners that were refused are never a group
  with no owner. Needs `GroupMember.Read.All`.
- **The ownership inspection shows a site's Microsoft 365 group beside it.**
  Where the site enumeration and a group collection are in the evidence, each
  row says whether the site is connected to a group and how many of that
  group's owners are users. A group owner is not a site collection
  administrator, with one exception that is read and not assumed: when the
  group among a site's administrators is the owners claim of the group the
  site is connected to, by the same identifier, its owners are the people
  behind it. They are then counted as a range, at least the larger of the two
  lists and at most both together, because nothing read says whether a named
  administrator is also an owner. Proved against a tenant on 2026-11-12.

- **A Microsoft Graph read signs in as the person, through the registration
  already in use.** With an application registration and no certificate,
  `m365g entra guest list` and the other Graph reads ask for a delegated token
  for the scopes their collector declares and no others; a session kept by
  `login` answers without asking: proved against a tenant on 2026-11-12, where
  one kept sign-in served both reads. Until now the engine had no delegated
  path to Graph and a token had to be obtained outside it. A scope nobody consented
  to is asked for at the sign-in and is the person's to grant there.

- **`m365g governance inspect ca-coverage`, the fourth composed scenario.**
  Whom each Conditional Access policy names, whom it leaves out, which other
  conditions narrow it, and whether it is enforced, reporting only, or off,
  read from the policy's own definition in evidence the existing collector
  already produces. `--policy-id` shows one. It states that this is the
  static scope and not who a policy applies to: no group was expanded, a
  definition is not a sign-in, and policies combine.

- **`m365g entra app list`, and the `applications` collection behind it.
  Proved against a tenant on 2026-11-11.** One document per
  application registration: how many secrets and certificates it holds, when
  each ends, and how many permissions it asks for, by kind. A secret's value,
  its hint and a certificate's bytes or thumbprint are never written. A
  credential list the service did not return is `missing`, never empty. Needs
  `Application.Read.All`.
- **`m365g governance inspect app-exposure`, the third composed scenario.**
  Which applications hold a credential that had ended or ends within a window
  (`--expires-within 30d`). It measures from when the evidence was collected
  and never from the clock, so the same evidence always gives the same answer.
  What an application asks for is shown as asked, not granted.

- **`m365g spo site admins`, and the `sites-owners` collection behind it.** Who
  administers every enumerated site, read by opening each site as the identity
  already signed in. A site that will not open or will not answer gets a
  document saying so, and an empty answer is never published as a site with no
  administrators. Proved against a tenant on 2026-11-11, where some sites
  refused and some answered nothing.
- **`m365g governance inspect ownership`, the second composed scenario.** It
  compares the administrators a site names with a number the operator chooses
  (`--minimum-owners`, default 2) and reports `meets`, `at-least`, `fewer` or
  `not-established`. A group is never counted as one person or as none: a
  site whose named administrators fall short and which also has a group is
  `not-established`, because the group was not expanded.

- **`m365g entra guest list`, and the `guests` collection behind it.
  Proved against a tenant on 2026-11-11.** One document per guest
  account, keyed by the directory's object id, and one for the tenant with how
  many were read. Six properties are requested and none names a person. A
  refusal is never an empty directory, a read that stops part of the way keeps
  what it read and publishes no total, and an account the service returns
  that is not a guest is not written as one. Needs `User.Read.All`.

- **`docs/COMMAND-REFERENCE.json`, a derived reference of every command.** One
  entry per command with what it reads, the permissions recorded for it, the
  rules it feeds, how far it was proved and examples, generated from the
  capability manifest and the grouping and scenario tables and checked by the
  release gate. It is what a documentation site reads instead of retyping.

- **`m365g spo sharing list`, and the `sites-sharing` collection behind it.**
  What every enumerated site permits, read site by site: the enumeration
  supplies the addresses and every value comes from the site's own read,
  because a filtered enumeration does not populate the setting. A site whose
  read is refused still gets a document saying so. Proved against a tenant on
  2026-11-11.
- **`m365g governance inspect external-access`, the first composed scenario.**
  It joins what each site permits to what the organisation permits, over
  evidence already collected, and reports what is in force for each site and
  why. It reaches no tenant and no outcome, drops no site, and names what it
  does not establish: guests, what is in fact shared, and who can reach what.
  `--out FILE` keeps the inspection with the digest of the evidence it read.
  When a guest collection is in the evidence it reports the guest accounts by
  condition (enabled, disabled, invitation accepted or pending) and states that
  they are joined to no site: a guest existing and a site permitting guests
  are two facts, and nothing read connects them.

- **`m365g spo hub list`, and the `hubs` collection behind it.** The sites
  registered as hubs and how each is set: whether joining needs approval,
  whether association is restricted and to how many principals, whether it has
  a parent hub. One tenant document carries the count, so a tenant with no hub
  is an observation and not an empty directory. It feeds no rule, by decision:
  Microsoft publishes no position on how hubs should be set, and the reader is
  the operator and the report. Proved against a tenant on 2026-11-11 and
  counter-checked against the site enumeration of the same session.

### Fixed

- **The Exchange forwarding collector could not write evidence.** It built its
  envelope without declaring who was collecting, and the envelope refuses to
  exist without a provenance, so the first run against a directory signed in,
  read and ended with nothing. It declares it now and closes its session when
  it is done. `EXO-FORWARD-001` and `EXO-FORWARD-002` were then run against a
  tenant for the first time, on 2026-11-12, and both decided.

- **SharePoint's own refusal was recorded as an absence.** `Access is denied`
  (E_ACCESSDENIED) did not match the pattern for a denial and was written as
  `missing`. It is `permission-denied`. Found on the first tenant-wide read of
  site users, where sixteen sites answered that way.

- **A token inside a sentence was not removed from a failure message.** Only
  a token alone on its line was. Both are now.

- **The terminal view printed a family of facts as the names of its own keys**,
  `{raw, state, value}`, for every collection whose facts are grouped. It now
  prints one line or column per fact, named `family.fact`, with the value that
  was observed, and a state in square brackets where nothing was.

- **`login` failed on PnP.PowerShell 3.4.1 after signing in.** The collector
  read a property the connection object no longer has. The session's scopes
  and directory are now read from its own token's claims.
- **A login that failed after the session opened left the sign-in stored**
  while reporting that nothing was kept. It is now removed before the failure
  is reported.

### A run can be limited to some collections

`run --only sites,owners` attempts those collections and no others, by the
names `collect` uses. The plan still lists every collection: the ones left out
are shown as left out, because what a run did not read is part of what its
report means.

### Help says where to start, and a failure says why

`m365g --help` opens with the first commands somebody needs and lists the
commands by group. `--help` on a grouped read says what it reads, the
permissions it needs, how it signs in, which rules it feeds and whether it has
been proved against a tenant, from the capability manifest. A collection that
fails says whether the sign-in was refused or the identity was not permitted to
read, and what to do next; where the cause is not recognised it shows the
collector's own last words and guesses nothing.

### A read answers in the terminal, and `--output` means the same everywhere

`m365g spo site list` prints what was read: as text, or as `json`, `csv` or
`md` with `--output`. The JSON view is the evidence documents themselves.
`--evidence-out` keeps the evidence; without it what is shown is a view, the
documents are not kept, and the command says so. `--output` is also accepted
wherever a command took `--format`. Every earlier spelling still works
unchanged, `collect --output <directory>` included; `docs/CLI.md` holds the
table and the precedence.

### Commands are grouped, and every earlier name still works

`m365g spo site list`, `m365g entra ca list`, `m365g rule list`,
`m365g governance run`: a command is found by its service, then the thing, then
what to do with it. Each is the earlier command by another name and behaves
identically; `docs/CLI.md` holds the table. A group named on its own lists what
it holds.

### A session can be kept, and only because somebody logged in

`m365g login` signs in to one tenant and keeps the session, so the collections
that follow do not ask again. `status`, `logout` and `connection list`, `use`
and `remove` manage what was kept. Nothing else changed its behaviour: without
a login every command still signs in for itself and leaves nothing behind.

**The token is never held by this engine.** It is written by the sign-in
library into the operating system's protected storage. Where that cannot be
established, which is Linux with no keyring, `login` refuses rather than let
the library fall back to an unprotected file, and it checks what is on disk
after the sign-in as well as before it.

**A session is for one tenant and is not an authorization.** A command aimed at
another tenant ignores the active connection and says so, and `login` reports
what the identity may read separately from the fact that it signed in.

**Every SharePoint collection reuses it.** `docs/CLI.md` names the ones that
do not and why.

### The licensing collection no longer leaves a sign-in behind

The Microsoft Graph PowerShell SDK keeps a delegated sign-in for every later
session of the same user unless told otherwise, and reuses one that is already
there. The licensing collector did not tell it otherwise. It now confines its
sign-in to its own process.

### The command is `m365g`, and nothing else is renamed

`m365-governance` is fifteen characters somebody types dozens of times in a
session, and an executable does not have to repeat the product's name back at
whoever is running it. The wheel now installs `m365g` alongside it, resolving to
the same entry point.

**The old name is a compatibility alias and stays.** Scripts, runbooks and
consumers that invoke this engine as a subprocess already use it, and breaking
those buys nothing. Both console scripts are asserted in the suite and in the
clean-install gate, because the alias is the half that rots: it is exercised on
machines this project never sees, and its failure mode is a runbook reporting
`command not found` months later under a green gate.

**`--help` prints the name that was invoked**, rather than one hardcoded name
for everybody. Usage a reader cannot paste back into the shell they typed it in
is usage written for somebody else, and the readers it failed for were exactly
the ones still on the alias.

**Nothing else moved**, and that is the point of the change rather than a
caveat on it: the distribution is still `m365-governance-as-code`, the Python
package is still `m365_governance`, the schema `$id`s are unchanged, and the
`produced_by` string that travels into every migration document still reads
`m365-governance <version>`. Those identify the product inside artefacts that
already exist in the world. Proved by producing the canonical bundle twice from
one evidence file, once under each name: byte for byte identical.

---

## 1.0.0b9 — 2026-11-06

### `setup` does the setting up (`D90`)

A person who is not an administrator installs the command line, runs `setup`,
and reaches a first report without knowing what Entra ID, PnP.PowerShell or an
application registration is. In a terminal, `setup` now:

- installs or updates PowerShell 7 and PnP.PowerShell to their latest stable
  release when the person agrees, PnP for the current user only;
- asks for the SharePoint address, and derives the admin centre, the root site
  and the tenant's `onmicrosoft.com` domain;
- obtains the application registration: it registers it when the person is an
  administrator and agrees, takes the id of one that already exists, or writes
  `m365-governance-admin-request.txt`, the request an administrator acts on,
  when they are not one or the registration is refused;
- writes the project file and offers `connect`.

**The registration is this engine's one write to a tenant**, made only by
`setup` and only on explicit agreement, under the person's own sign-in. No
other command reaches it, and a test holds that. Without a terminal nothing is
asked or agreed; `--install` and `--register` say yes in advance for scripts,
and `--application-name` and `--device-login` shape the registration.

### The registration asks only for what the collectors read

It asks for SharePoint `AllSites.FullControl` and Microsoft Graph `User.Read`.
Without named permissions PnP also asks for Group.ReadWrite.All,
User.ReadWrite.All and TermStore.ReadWrite.All, which nothing here uses.

### Fixed

- The registration command `setup` printed was split over lines ending in a
  backslash, which PowerShell does not continue: the first line ran alone. It
  is printed on one line.
- `connect`, `collect` and `run` refused a missing identity without saying how
  to obtain one. They now point to `setup`.
- `diff` printed each resource as a Python dictionary. It names the resource's
  type and id.

---

## 1.0.0b8 — 2026-08-22

**Everything below was found by running this engine against a real tenant, or
by a gate written after it was.** Every one of them passed every test that
existed, because every one of them was a defect a test could agree with.

### The tests could reach a tenant, and did

`conftest` said `nothing here reaches a network or a tenant` in its first
sentence and nothing enforced it. Giving `--output` one meaning removed a
refusal a test asserted; with nothing to refuse, the test ran the collector,
PowerShell opened an interactive sign-in, and a browser asked the person running
`pytest` to authenticate against whichever directory they were signed into.
A guard now refuses any test that launches a shipped collector, naming the test,
before a process exists.

### A run threw away eight families of evidence

`run` gave every slice the same output directory and every slice names a
document after the resource it read, so nine slices reading one site all wrote
`<site>.json` and the last one won. The accounting then reported the losers as
having written nothing and called them `failed`. On one real site: before, five
rules produced a result; after, all twenty-one did.

### A property that is not a boolean, and every cast to one said true

`DenyAddAndCustomizePages` returns an enum of `Unknown`, `Disabled` and
`Enabled`, and `Enabled` means the DENY is enabled. A site that PERMITTED custom
script was collected as denying it and the report said it was protected. Found
by setting the state in a tenant and collecting again.

### New capability

- **`SPO-SCRIPT-001`**, the first rule outside the eight the SharePoint family
  shipped with. A pass carries what it does not settle: blocking custom script
  stops nine file extensions and `.html` is not among them, and a site blocked
  today may have been closed by an administrator or by the Microsoft default
  that arrived on 15 September 2025.

- **Per-SKU capacity semantics.** `capacity_kind` and `aggregation_eligibility`
  on every observed subscription, with the documented rule that classified it.
  Nothing is `comparable` from `subscribedSkus` alone, and that is the result
  rather than a gap: `prepaidUnits.enabled` is not seats purchased, and a SKU's
  presence is not a purchase. `prepaidUnits` carries all four counters.

- **The commercial subscription surface**, joined by `subscribedSku.subscriptionIds`
  to `companySubscription` at `/directory/subscriptions`, beta only. Seats are a
  like-for-like unit; `isTrial` false establishes that a subscription is not a
  trial and does NOT establish that anybody bought it. A group whose basis is
  not established is not summed.

- **`data/evidence-surfaces.json`**: the nine surfaces a claim may rest on, what
  each settles and what it does not, and thirty-six places to look. A portal is
  never a basis. A gate refuses any rule citing a host outside it.

### Behaviour change

- `--output` means a directory for every slice. It was a directory for one kind
  and a file for another, and the guard tested whether the path already existed,
  so the same command ran the first time and was refused the second.

- `connect` refuses a client id that is a documentation placeholder before
  opening a browser, and reports a missing address before an identity problem.

- An area read in part is no longer published as an area nobody read.
  `attention.unobserved` means what its own contract says it means.

### New capability

- **The evidence coverage matrix.** `capabilities --domains`, and `domains` in
  the manifest: every Microsoft 365 surface this engine claims to govern,
  **including the ones it cannot observe at all**. A catalogue built from what
  exists answers *what did we write*, and every entry in it works, so it reads
  as competence; ten SharePoint capabilities and no mention of Exchange is a
  true list and a false picture. Eight of the twelve domains are `not-started`,
  each with the question it fails to answer, because an absence is only legible
  beside the question it leaves open.

- **`not-started` is not a weaker `none`.** `none` means a collector exists and
  has only ever run offline. `not-started` means there is no acquisition
  surface here at all, and it is the state that makes the document honest.

### Behaviour change

- **A domain carries no state of its own beyond `not-started`.** An aggregate
  over unlike observations is the artefact `D5` refuses: a domain holding one
  proven surface and one unproven one is not half-proven. It publishes the
  state of its **least proved surface**, which is a fact about a particular
  surface, and a count per state.

- **No domain enters as supported.** There is no field that says so, and a test
  fails if one appears. The rule is written because the inflation has happened
  three times on single slices: `spfx`, `licensing` and `conditional-access`.

### Contract version change

| Contract | Was | Is | Why |
| --- | --- | --- | --- |
| `capability-manifest` | `1.1.0` | `1.2.0` | `domains`, required; `1.1.0` archived with its digest |

### Not established

- **Nothing new was observed.** Every state on the matrix is the state its
  slice already published. The matrix reports what was proved; it proves
  nothing itself.

---

## 1.0.0b7

The release that makes the desktop path real: evidence becomes a canonical
bundle without reaching a tenant again, and three observation surfaces arrive
that decide nothing on purpose.

Every claim below is classified. **New capability** is something the engine
could not do before. **Behaviour change** is something it did differently.
**Contract version change** is a shape a consumer validates against.
**Known limitation** is a boundary this version has and keeps. **Not
established** is something nobody has observed, named here so that its absence
is not read as an absence of the problem.

### New capability

- **`evaluate --bundle` writes the folder a consumer opens, from evidence that
  already exists.** The portable folder was reachable only through `run`, which
  collects first, so somebody holding good evidence — a previous collection, a
  pipeline, a colleague's export — had to reach the tenant again to obtain the
  packaging. What was read and how it is carried are different questions. It is
  the same writer `run` calls, asserted against that writer's own bytes rather
  than against a shape described in a test, and it reaches no tenant: the whole
  desktop experience is provable offline against frozen evidence.

- **Microsoft 365 licensing evidence.** `collect licensing` reads what is
  assigned in a tenant and whether the usage reports are permitted to name the
  people who hold it, through Microsoft Graph rather than PnP. Four independent
  coverage areas — `assignment`, `usage_identity`, `usage`, `dependency` — and
  completing one implies nothing about the others. Microsoft conceals user names
  in usage reports by default and the same setting reaches Graph, so in a default
  tenant **usage cannot be joined to a user**; the reports also cover a window,
  arrive 24 to 72 hours late, and lose a deleted user's data within 30 days. Each
  of those is a fact in the evidence rather than a footnote.

- **Page-execution and customization surfaces.** `collect customization` reads
  the custom script setting where a tenant-scoped read was made, whether the
  identity holds `AddAndCustomizePages`, whether the Site Pages web feature is
  present, whether the Site Pages library is readable, and whether it carries
  unique permissions. It answers *what surfaces are observable here* and refuses
  *is this site safe*.

- **Agent governance: a count that travels with the population it counts.**
  `count: 3` reads as *this tenant has three agents* to anybody who did not write
  the collector, and it is not that: it is three `.agent` files in one site's Site
  Assets library, enumerated by one identity at one moment. The evidence carries
  `population`, `acquisition_method` and `populations_not_observed`, the last
  naming what this method cannot reach — an agent built in Agent Builder is not a
  file in a library. **An inventory surface defines a population; it does not
  define existence outside that population.**

- **Microsoft Entra ID, starting with the access-policy surface.**
  `collect conditional-access` reads Conditional Access policies, the named
  locations they reference and the Security Defaults state in one session, and is
  the first collector here that does not run PowerShell. An area that could not be
  read produces a document carrying the state and the reason: writing nothing
  would leave a directory indistinguishable from a tenant with no Conditional
  Access at all, and a rule over that would pass.

- **`setup`, `connect` and `run`.** The journey is three commands: `setup`
  prepares the machine and writes the target down, `connect` proves the identity
  can work here, `run` collects, evaluates and reports. Choosing among ten slices
  was a decision this engine can make from the target it was given.
  `m365-governance.toml` carries the tenant and site addresses, the application
  registration and the authentication mode; the command line always wins, the file
  that was read is named on every run, and a key naming a credential is refused
  rather than ignored.

- **`connect` answers whether an identity can work here, not only whether a
  sign-in succeeded.** `Connect-PnPOnline` succeeds with zero permissions granted,
  so one read is attempted and reported separately, and `not-attempted` is never
  reported as established. A certificate now actually reaches the tenant: the
  arguments were validated and then dropped, so the one command whose purpose is
  to prove an application registration could not prove it for the identity an
  unattended run uses.

- **`capabilities` publishes what this engine can do**, as a contract rather
  than as prose, and `--questions` projects the same document as *what can it
  tell me* rather than *what does it touch*.

- **`--period` on `collect`**, so the licensing usage window can be asked for at
  all. Microsoft's four values, and no default invented here.

- **`doctor` names the modules a collector needs**, with the acquisition surface
  each one serves and the exact `Install-Module` command, so a machine that cannot
  run a collector says which install is missing rather than reporting an empty
  tenant. It also says how to install PowerShell 7.

### Behaviour change

- **The bundle is produced by the engine being published**, not by whatever
  `m365-governance` the PATH resolves to. It resolved to nothing here and every
  sample was skipped in silence, because a fixture that failed to evaluate was a
  `continue`. A consumer had already vendored a bundle three samples wide. A
  skipped fixture now fails the publish, and the bundle carries seventy-one.

- **A shipped assessment its own verifier refused.** An assessment's identity is
  derived from the bytes of its parts, the cascade rewrote the contract each part
  declares, and the document reached a consumer carrying digests of what it used
  to say. Both assessment fixtures are now verified, with the verifier a consumer
  uses; before this, one of the two was read by no test at all.

- **A path that is not there is a refusal, not a result.** `evaluate`, `assess`,
  `stats`, `report`, `verify` and `diff` raised `FileNotFoundError` under exit
  `1` — the code reserved for a negative governance result — so a typed path
  reached a pipeline as a failing rule. It is exit `2` and one sentence.

- **A report names the resource it is about.** The header read `resource["id"]`,
  a key no evidence document has ever carried, so every markdown report printed
  `<unknown>` beside a title that had the name in it all along.

- **A rule now has to match the workload as well as the resource type.**
  `tenant` is a type name in every workload, so a SharePoint tenant rule applied
  to an Entra tenant document the moment a second workload existed.

- **An interactive sign-in no longer goes wherever the browser happens to be
  signed in.** The collector resolves which directory owns an address before
  signing in; where nothing owned it, it signed in anyway and reported what it
  found in an unrelated directory as an answer about the address that was typed.
  Refused now, for every mode. A certificate proceeds: `-Tenant` names the
  directory.

- **A slice that will not be attempted is reported, never dropped.** `run` prints
  the whole catalogue with a verdict against each: a run that quietly skipped half
  its slices produced a report that looked complete to the only person who could
  tell that it is not.

- **An identifier that cannot be an application registration is refused before
  the network**, instead of starting PowerShell, opening a browser and being
  diagnosed by Microsoft in a window outside the terminal.

- **`spfx` is classified at what it establishes.** Both catalog scopes were
  observed and no solution in either was behind its version, so the branch that
  reports a finding has never been produced by a real catalog. It is
  `negative-only`, not `full`. **This is a downward correction of a published
  claim**, and it is the one number in this release that got smaller.

- **A `--rules` path that is not there says so**, instead of reporting that the
  rules do not validate. **Every `--help` names the manual.** **This engine says
  what it says on a console that is not UTF-8.**

### Contract version change

Every version below is recorded in `data/published-contracts.json` with the
digest it was published under, and a test reads it.

| Contract | Was | Is | Why |
| --- | --- | --- | --- |
| `evidence` | `3.0.0` | `3.1.0` | `tenant.how` and identity fields; additive |
| `collection` | `1.0.0` | `2.0.0` | a required `identity.method` an earlier document lacks |
| `comparison` | `3.0.0` | `3.1.0` | references moved to an optional addition |
| `connection` | `1.0.0` | `1.1.0` | `reason` and `authorization`, both optional |
| `assessment` | `4.0.0` | `4.1.0` | cascade from `evidence` |
| `run` | `4.0.0` | `4.1.0` | cascade |
| `run-set` | `4.0.0` | `4.1.0` | cascade |
| `capability-manifest` | — | `1.1.0` | new in this release, then a fifth live state |
| `migration-read` | — | `1.0.0` | new in this release |
| `migration-verification` | — | `1.0.0` | new in this release |

- **Three published contracts had changed shape without changing name**, and
  nothing in the repository could say so. `collection/1.0.0`, `comparison/3.0.0`
  and `evidence/3.0.0` were edited after `1.0.0b6` published them: a consumer that
  had declared support for any of the three would have carried on declaring it
  while reading a different shape. The versions the cascade did move were moved by
  hand, and by hand is how these were missed.

- **A version's digest is recorded when the version is.** The generated manifest
  could not do this job: it is rewritten from whatever is on disk, so it agrees
  with a silent edit by construction. The ledger is written by hand, disagrees,
  and found all three.

- **`evidence/3.1.0` says how provenance knows which tenant a document is
  about**: `tenant.how` is `requested`, `public-discovery` or `observed`.
  `tenant.id` is null throughout this engine, so the host carries the identity,
  and that host is the address the caller asked for, verified by nothing. Every
  document written today says `requested`.

- **`capability-manifest/1.1.0` adds a fifth live-validation state, `partial`.**
  Four states could not describe a slice that reads several independent areas and
  has observed some of them: `full` claims a path that was not taken, and
  `provider-only` says this slice's own path read nothing, which is false when it
  read two of its four. There was no honest value, so licensing would have shipped
  carrying a wrong one — and a wrong state is worse than a coarse one, because
  everything downstream derives from it rather than from the sentence beside it.

### Known limitation

- **Licensing produces no conclusion about changing an assignment**, and will
  not until dependency evidence exists. That conclusion needs evidence of use
  **and** of dependency; this reads the first at best. `dependency_evidence` is
  recorded as missing by construction so that a usage figure cannot be read as an
  answer.

- **There is no total number of licences.** `units_purchased` existed and was
  removed rather than corrected: it summed `prepaidUnits.enabled` across SKUs and
  returned a seven-figure number on a tenant with a few dozen assigned seats —
  arithmetically correct and meaningless, because the count means something
  different on a paid seat SKU and on a free or effectively unlimited one. It is
  not replaced by a better total. SKUs are published one row each.

- **No rule reads licensing, customization, agents or conditional-access.** Four
  of thirteen slices feed no rule, and each one names its consumer instead.
  Microsoft documents the customization controls as reaching less than their names
  suggest and in two cases prints the limit itself; it publishes no normative
  conclusion about which Conditional Access policies an organisation should have.
  A threshold invented here would make a pass mean nothing. Widen what can be
  observed first; decide what may be concluded after.

- **The fact vocabulary cannot separate *unread* from *unset*.** A fact's state
  is one of `observed`, `missing`, `not-supported`, `permission-denied`, `partial`
  and `invalid`, and none of them means *this run did not make that read*. It is
  carried as `missing` with a sentence saying so. For a product whose claim is
  that an unknown is never a pass, that is worth deciding rather than working
  around, and the decision is queued rather than guessed.

- **This engine writes nothing to a tenant and acquires no credential.** It
  names the command that produces an application registration; it registers
  nothing itself.

### Not established

- **The licensing usage report has never been requested from a real tenant**,
  and dependency evidence is collected by nothing. Licensing is published as
  `partial` for exactly that reason: assignment and report identifiability were
  observed against a real directory on 2026-08-21, and the other two areas have
  never run.

- **`customization` has never run against a tenant.** It is published as
  `none`: offline tests only, which is to say the collector behaves as somebody
  believed the API behaves.

- **The `conditional-access` slice has not itself been run against a tenant.**
  The transport underneath it has, against the whole answer matrix; the slice's
  own path has not. It is published as `provider-only`.

- **`spfx` has never produced a finding from a real catalog.** See the downward
  correction above.

- **`tenant.how: observed` is claimed by nothing**, and will not be until a
  collection path for the directory identity is proven on a tenant.

- **Every state above is published in the capability manifest and in
  `docs/LIVE-VALIDATION.md`**, per slice, so that none of this has to be
  remembered.

## 1.0.0b6

`connect --format json` becomes a contract, having been argued not to be.

**The reasoning was wrong and it is worth saying how.** The first version
published this shape and called it deliberately unversioned, because a session
ends when the process does and so has nothing to persist. That answers the
wrong question: persistence is not the test, **dependence** is. A consumer
already parses it to decide whether a collection may start, and a shape
somebody depends on is a contract whether or not it is called one — the only
difference being whether it can change without anybody noticing.

- **A new contract**, `connection/1.0.0`, generated model and all. It describes
  an attempt rather than a resource, which is why it is a contract of its own
  and not a corner of the evidence: no rule reads it, no assessment carries it,
  and it produces no finding.
- **`address` and `session` are separate blocks**, and `observed_tenant_id` may
  never be filled from `resolved_tenant_id`. The schema says so where somebody
  editing it will read it.
- **`address.host` is null when nothing was resolved**, found by validating the
  document for an attempt where the collector never ran: echoing back the
  address that was asked for would have put a request where a reader expects a
  result. What was asked stays in `requested`.

Not in this release, and a decision of its own: whether evidence provenance
gains the resolved id at all. It would need a field with its own name and its
own semantics, and a new version of the evidence contract — never
`observed_tenant_id`, which means what a collection saw.

## 1.0.0b5

Two commands' worth of honesty about reaching a tenant, and the release gate
that should have existed before `1.0.0b4` went out.

### `connect`: the other half of `doctor`

**Nothing answered whether you can reach the tenant.** `doctor` reports whether
this installation is sound. Whether the application registration in front of
you can reach the tenant in front of you, and as whom, was found out several
minutes into a collection, from a failure that looked like a tenant problem
rather than a consent problem.

- `m365-governance connect --client-id X --tenant-url Y` opens a read-only
  session, streams what the collector prints — including the device code
  somebody has to read off the screen — and reports what was established.
  Four words rather than a boolean: `established`, `refused`, `unreachable`,
  `cancelled`. A tenant that answered and would not have us is a different
  sentence from one that never answered, and collapsing them sends a person to
  check their network when the answer was consent.
- **Two questions, and one field would answer neither.** `connect` reports
  *address resolution* and *the authenticated session* as separate blocks:

  ```text
  Address resolution
    <host>  owned by  <directory id>
    Public discovery, and no session was involved.

  Authenticated session
    identity   delegated
    observed   not established
  ```

  Which directory owns an address is answerable by anybody, from public OpenID
  discovery, without a token — measured against a real tenant with an empty
  MSAL cache, and separately against the endpoint itself with no authorization
  header. Which directory a session operated in is answerable only by the
  session. **A GUID the whole world can obtain without reaching a tenant is not
  evidence that a collection looked at it**, so `resolved_tenant_id` and
  `observed_tenant_id` are separate and the second is null.

  The address resolves *before* the sign-in and is reported whatever the
  sign-in does: a tenant that refuses us still has an address, and somebody
  diagnosing a consent problem is helped by knowing which directory they were
  actually pointed at.

- **It never says which organisation answered.** A host is an endpoint; the
  identity is the directory id, and no collection path for it is proven on a
  tenant. So a successful sign-in reports the address and
  `identity: not-established`, and says why in the report itself.
- It writes no evidence and produces no document. A connection is not an
  observation about a resource, and it is deliberately not a contract: what it
  reports is the state of a session that ends when the process does.
- A `Connect` mode in the collector, which writes nothing and returns before
  any evidence exists.

**A documented path for the directory identity exists, and we said there was
none.** `Get-PnPTenantId -TenantUrl` is documented as not requiring an active
connection. Recorded in `docs/COLLECTION-PATH-AUDIT.md` as
`needs-tenant-validation` rather than implemented: documentation proves the
cmdlet exists and what it accepts, and only a run proves it returns a value.

**The measured surface was counting comments as calls.** `used()` in
`tools/surface.py` was a regular expression over the collector's source, so the
moment a comment explained why `Get-PnPTenantId` was *not* being called, the
published document said it was. It reads the syntax tree now, which is what the
read-only gate has always done to the same files, and a test freezes it.

### The gate that was missing after the upload

**A successful upload proves the file arrived. It proves nothing about whether
anybody can install and run it.** `release-check.sh` proves the wheel this
repository builds; nothing proved the wheel a stranger downloads, and twice a
version uploaded cleanly and was wrong on arrival — `1.0.0b2` with an install
command that resolved to nothing, `1.0.0b4` with one naming `1.0.0b3`. A
release description is frozen at upload, so neither could be corrected without
spending another version.

- `tools/post-release-check.sh` creates a throwaway environment, installs from
  the **public index**, and refuses unless the program reports the version that
  was released, `doctor` is happy, packaged evidence evaluates and decides
  something, the commands a reader is given all run, and the contract bundle is
  in the wheel. Then it destroys the environment.
- `publish.yml` runs it after every publish, waiting for the index to serve the
  version rather than assuming it does.
- `docs/RELEASING.md`: **until it passes, the version is uploaded rather than
  released**, and the site follows in the same slice.
- **`pip install` is the wrong command for this, and on many machines it is not
  even possible.** A modern Python refuses to install an application into the
  system environment (`externally-managed-environment`, PEP 668), which
  Homebrew's Python, Debian's and Ubuntu's all enforce. The README now gives
  `pipx`, with a virtual environment as the alternative.
- The README's status line was stale in every number it carried: it claimed 18
  rules, a ten-mode collector, 8 profiles, ten commands and 350 tests at 91 per
  cent. Measured: 20, twelve, 9, 13, and 802 tests at 90 per cent.

## 1.0.0b4

A collection now reports what it is doing while it does it, and says what it
managed to do when it stops. Both were missing, and the second one is a new
contract.

**A collection had no account of itself.** The only thing a caller could read
was a process exit code, and a run that reached two hundred of three hundred
sites and then lost its connection had the same value as one that never
authenticated. The first produced evidence worth two hundred sites. That
collapse is made nowhere else here: coverage keeps `requested` and `completed`
apart, and a rule answers `unknown` rather than failing when the gap could
change its answer.

- **A new contract**, `collection/1.0.0`. A `collection-manifest.json` is
  written beside the evidence, on every path including the failure that
  produced no evidence at all. It carries the state, the facts behind it, what
  was asked for, what was observed, the identity that looked, the coverage as a
  union of the artefacts' own, every artefact with a digest over its bytes, and
  a digest over itself. Full contract in
  [docs/COLLECTION-MANIFEST.md](docs/COLLECTION-MANIFEST.md).
- **Four states** where there was a boolean: `completed`, `partial`, `failed`,
  `cancelled`. `partial` is not a failure and `collect` exits `0` for it.
  `cancelled` is set by the caller and never inferred from an exit code.
- **The collector's output streams.** It was buffered until the process exited,
  so `collect sites` against a large tenant printed nothing for however long it
  took and then printed everything — including the line saying how many sites
  the identity had enumerated.
- **`evaluate` states the bound before the results**, on stderr, where a
  manifest exists. Where none exists it says nothing: evidence collected before
  this contract, or exported from elsewhere, carries no account of its own
  completeness, and inventing one would report a gap that was never measured as
  an absence of gaps.
- **A manifest is not evidence.** `collect` does not count one as a document it
  wrote, and `evaluate` does not hand one to the evaluator.
- **Two collections into one directory no longer destroy each other's record.**
  The second carries its own short identity in the filename. Overwriting would
  have removed the only statement that the first was partial.
- The canonical form moved to `m365_governance/canonical.py`. Two documents now
  publish a digest a recipient recomputes, and a second copy of those four
  lines would be a second definition of the canonical form.
- **The model generator refuses two records with one name.** Found by adding
  this contract: it emitted three records called `Versions` and two called
  `Coverage` into one namespace, all different shapes. Every file was
  individually correct, the manifest was consistent, and the bundle would not
  have compiled — which nothing here would have said, because nothing here
  compiles it.

Two defects the contract itself exposed, both found by reading a manifest it
had just written rather than by reading the code:

- **A clean exit that wrote nothing reported `completed`.** The state is now
  `failed` whenever there is no artefact, whatever the exit code: no usable
  artefact is what the contract calls `failed`, and telling a consumer that
  everything was read by a collection that wrote nothing down is the
  rounding-up these states exist to stop, made by the type meant to stop it.
- **A dry run had a state.** It reaches no tenant and gave a collector nothing
  to do, so asking for one now refuses instead of answering `completed` about
  an estate nobody looked at.
- The reason an area was not read reached the manifest and stdout as a Python
  dict repr, braces and quotes included, where a sentence belonged.

What is **not** in this release: an assessment still does not record which
collection produced its evidence or in what state that collection ended. That
costs an assessment contract version and is the next step.

## 1.0.0b3

A correctness fix, not a cosmetic one. `1.0.0b2` reported the wrong version of
itself, and signed its assessments with it.

`__version__` was a literal in `m365_governance/__init__.py`, beside the one in
`pyproject.toml`. Bumping the packaging version to `1.0.0b2` left the literal at
`1.0.0b1`, so the wheel was named for one version and the program answered with
another. Nothing caught it: the publish workflow compares the built filename to
the release tag, and those agreed. The drift was between the filename and the
running program.

The naming half is cosmetic. The other half is not. That value travels into
every assessment as `engine_version`, so an assessment produced by `1.0.0b2`
states that `1.0.0b1` decided it. In an engine whose whole claim is that a
conclusion can be traced back to what produced it, a version that lies is not a
typo. The generated contract manifest carried the same stale number, so a
consumer comparing contract versions across the two releases saw no change.

- `__version__` is now read from the installed distribution metadata, which
  comes from `pyproject.toml`. One source, and no way to bump one without the
  other.
- `tests/test_version.py` compares the packaging version with what the program
  reports, both by import and through `--version` as a user would run it, and
  refuses to let the not-installed fallback pass as a real version.
- The contract manifest is regenerated.

`1.0.0b2` stays in the history as a release with a known defect. It is not
withdrawn and its number is not reused.

## 1.0.0b2

The first release whose project page is right. Nothing in the engine changed.

`1.0.0b1` shipped a README whose banner used a relative path and whose install
command omitted the pre-release pin. GitHub resolves a relative path against
the repository; PyPI has none, so the project page opened with a broken image.
And `pip install m365-governance-as-code` resolves to nothing while the only
version is a pre-release, which is the first command anybody was given.

A release description on PyPI is frozen at upload, so correcting the file could
not correct the page. This version is what publishes the corrected one.

- README: absolute URL for the banner, `==` on both install commands.
- README: `doctor` no longer claimed to print where the packaged fixtures live,
  because it does not. The command that resolves the directory is given instead.
- README: badges for the published version, the Python versions CI runs against,
  the licence and the state of `main`, each with a line saying what it reports
  and what it does not.
- `docs/RELEASING.md`: the publishing procedure, including the two things that
  cannot be fixed after an upload.

## Unreleased

### Removed

- **The support link, from this repository.** The badge, the section in the
  README, the paragraph in CONTRIBUTING and `.github/FUNDING.yml` are gone. The
  product explains the software, documents how it is licensed today, and asks
  for nothing; support for the writing and the research lives on ph7x.com,
  where what is being supported is the publishing.

  It was an allowed exception in the strategy guard until now, and that
  exception is what made the ambiguity possible: *the coffee link stays* was
  read as everywhere rather than as on the site. It is a forbidden pattern now.
  A named exception is a decision somebody has to remember; a forbidden pattern
  is one they cannot forget.

### Added

- **A result carries the rule's own title.** An id identifies; a title says
  what was checked, and it is what a person cites in a sentence.

## Unreleased

Self-contained
installation. Before this, `pip install` produced a command-line tool with none
of its own content, and `explain` was the only command of ten that worked
outside a checkout.

### Added

- **The product ships inside the package.** `rules/`, `profiles/`,
  `schemas/`, `collectors/` and `fixtures/` moved to
  `src/m365_governance/data/` and are declared as package data, reached
  through `importlib.resources`.
- **A clean-install job in CI.** It builds the wheel, checks the wheel
  actually carries the content, installs it into an empty environment,
  changes to a directory that is not a checkout, and runs `doctor`,
  `list-rules`, `validate`, `evaluate` and `collect --dry-run` there. A final
  step fails if any path in the output reaches back into the workspace.
- **`--rules` and `--profile` are overrides, not defaults.** Omitted, the
  packaged set is used. Supplied, it is replaced entirely. **There is never a
  merge**, and every report now carries a `Rules:` line saying which of the
  two produced the findings.
- `resources.py`, `tests/test_resources.py`, and a `Installation` group in
  `doctor` reporting whether the installed package contains its own content.

### Fixed

- **`doctor` reported the default profile as selecting 0 of 16 rules** and
  then printed "Nothing is broken". A profile with no `rules` key selects
  every rule; the count read the raw value.
- **Two path defects, and the second was the dangerous one.**
  `Path("rules")` resolved against the working directory and failed loudly.
  `Path(__file__).resolve().parents[2] / "collectors"` was anchored to
  `__file__`, was correct from `src/`, and pointed at
  `lib/python3.x/collectors` from site-packages: plausible, and absent. A
  test now walks the AST of every module in the package and fails on any
  `.parents[n]`, rather than searching the text, because two modules describe
  the defect in prose so that it is not repeated.
- `Development Status` classifier read `3 - Alpha` beside `version = 1.0.0b1`.

Epic B opened on the `1.0.0-beta.1` baseline. See
everything one identity cannot see. The milestone before it is closed and does not reopen.

### Added

- **Facts before design. Schema before mapping. Tenant before rule.** Written
  into [CONTRIBUTING.md](CONTRIBUTING.md) as a rule of execution rather than an
  observation: no external behaviour is implemented from memory, from a
  plausible name, or from secondary documentation, when a schema, an assembly
  or a specification exists and can be read. Where the normative source does
  not answer, the product declares the gap instead of filling it by
  plausibility.
- **`tests/external/`**, where those readings are recorded with their source
  and the date they were checked, and `tests/test_external_facts.py`, which
  enforces that every recorded fact is attributed, that a declared gap carries
  a usable reason, and that no code reaches for a value the recording does not
  contain.
- **The PnP 3.3.0 property sets**, read from the loaded assemblies: 490
  properties across four types. Every `-Includes` clause in the collector is
  now checked against them. Injecting `SharingCapability` into the
  classification clause fails the build, which is the defect that reached a
  tenant before this existed.
- **The SARIF 2.1.0 enums**, read from the schema. `result.kind` permits six
  values and `result.level` four. A prose summary of the same specification
  offered `redirect` and `hotspot`; the enum contains neither, and a test now
  says so. The kind-to-level constraint is recorded as unverified, and a test
  asserts no SARIF mapping exists until it is answered.

### Carried debt

- `Coverage` and `Collector is read-only` run only on the 3.13 matrix entry,
  so those two gates have the availability of a matrix of one. On 2026-08-06
  three runs were cancelled with zero steps executed and, when the incident
  eased, 3.11 and 3.12 passed while 3.13 did not, leaving exactly those two
  unproven. They passed on the next attempt with no change to the repository.
  Registered, deliberately not fixed: what was observed was runner
  availability, not a defect in the design.

---

## 1.0.0-beta.1

Classification, and the end of Epic A.

The eighth and last vertical slice of the SharePoint milestone, and the first
release the model is not expected to move under. See
the release notes above for what closing a service end to
end actually cost: eight slices, sixteen rules, and nine defects that only a
real tenant found.

### Added

- **`Classification` collector mode.** Reads the sensitivity label, the older
  classification string and the group connection from the site itself, with no
  administrative right required. Ten modes now.
- **`collect classification`.** No new command and no new profile: the three
  rules that read this evidence are the only ones that read it, so a profile
  naming them would repeat what the evidence already says.
- **SPO-CLASS-001** (`documented-guidance`), a site with neither a sensitivity
  label nor a classification string. Microsoft's own deployment model names the
  unlabelled site as the thing to go and find, which is what makes the basis
  documented rather than ours.
- **SPO-CLASS-002** (`convention`), a site carrying a label whose name could
  not be resolved. Classified, and no report can say as what.
- **SPO-CLASS-003** (`convention`), a group-connected site with no label, where
  privacy and external user access rest on settings nothing pins.
- Eight fixtures and the outcome matrix for all three rules, including the
  `invalid-evidence` path for each.

### Changed

- **An empty label is an observation, not a gap.** The first version of the
  collector reported an empty `SensitivityLabelId` as `missing` and then
  derived `classified: false` from it — an answer built out of three
  admissions of ignorance. A property that loaded and came back empty is
  SharePoint saying there is no label; only a property that could not be read
  is a gap. Run against 47 sites, the difference is between "none of these
  sites is classified" and "nothing here is known".
- A profile with no `rules` key selects everything, and the slice-pairing test
  now reads it that way. It previously required the key, which would have let
  a slice paired with `default` pass by evaluating nothing at all.

### Not done, on purpose

- **No fourth classification rule.** One of type `opinion` was allowed on
  condition that a real case existed. The validating tenant has no labels and
  no classification strings, so there was nothing to have an opinion about.
- **No `IsTeamsConnected`.** It is a property of the tenant record and PnP
  refuses to switch to the administration context after a device login.
  `GroupId` answers the weaker question with no administrative right at all.
- **No site privacy.** `PrivacySetting` is not a property of `SPOSite`. It was
  specified and it is not in the product.
- **Classification is never inferred from a site name.** A test asserts that no
  classification rule reads a title, a url or a template.

---

## 0.9.0-alpha

Activity, and the date that decides whether the rule means anything.

**Breaking changes:** none.

### Three dates, and only one of them is about people

| Property | Moves when |
|---|---|
| `LastItemModifiedDate` | anything changes an item, including a system process |
| `LastItemUserModifiedDate` | a person changes something |
| `Created` | for a site that never had a first change |

On the tenant, all three sites reported `LastItemModifiedDate` as **the day of
collection**. A search crawl, a sync or a retention job had touched every one
of them. The same three on `LastItemUserModifiedDate`:

```
home       10 days
training  440 days
root      573 days
```

A rule reading the first field reports nothing, confidently, for ever. This
one reads the second.

### Locked and archived are decisions, not accidents

`activity.changeable` is derived from `LockState` and `ArchiveStatus`, and it
is the rule's applicability. A site nobody may write to and a site nobody
wants are different findings, and reporting them together buries the decision
among the accidents. Both produce `not-applicable`, which is not a pass.

### `SPO-ACTIVITY-001`

`convention`, 365 days. Microsoft publishes no such period and provides site
lifecycle policies precisely so each organisation picks its own; the year is
ours and says so.

It reads writes and never reads, and the limitation says that too: a reference
site hundreds of people open and nobody edits fails this rule, and failing it
is the correct answer to the question asked.

### Coverage

Measured for the first time, and it found something. The bounded comparison
sat at 86 per cent with nearly the whole table from `ARCHITECTURE.md` never
executed. `tests/test_bounded.py` is that table, one case per cell. The engine
is now at 97 per cent and the project at 91, with a floor in CI.

### The read-only check is a step

It was a job, which meant a second runner and a second `actions/checkout` to
resolve. GitHub failed to resolve it twice in a row while the other job
resolved the same action in the same run. Three seconds of checking was not
worth a whole job's exposure.

316 tests.

---

## 0.8.0-alpha

SPFx, in two modes, and three rules that turned out to be unwritable.

**Breaking changes:** none.

### Two levels, because one of them is expensive

`SpfxCatalog` reads an app catalog in one call. `SpfxPages` opens every page
on a site and is opt-in, with `-MaxPages` and `-ModifiedSince` to bound it.
Against a real tenant: 18.0 seconds for the catalog, 5.7 seconds for two
pages.

A page that was skipped, capped or unreadable is never a page without
components. The evidence states which of the three it was, and the component
count is `partial` unless every page was opened.

### Three rules that cannot be written, and why

**No rule about an unused solution.** A component on a page reports a
`web_part_id`; a solution in the catalog reports the package id. On the tenant
those are `24cc778a-…` and `9a131334-…` for the same web part, and
`AppMetadata` does not list the components a package contains. The two cannot
be joined without matching on titles, and matching on titles is a guess in
whatever language somebody named the package in.

**No rule about a component without a package**, for the same reason. Every
component would look unidentified and the rule would fire on all of them for
ever.

**No rule about tenant-wide deployment.** `AppMetadata` has exactly seven
properties and none is that flag. It lives in the Tenant Wide Extensions list,
which this collector does not read.

All three are recorded in `profiles/spfx.yaml`, where somebody looking for
them will be.

### The one that could be written

`SPO-SPFX-001`, `convention`: a solution installed at an older version than
the catalog holds. Two version numbers the catalog reports side by side, and a
reader can check the finding against the numbers printed beside it.

### A collector that could not count

The first run reported 9 pages, 8 inspected and 7 that could not be opened.
Fifteen outcomes for nine pages. Every one of those numbers was believable on
its own, and a report built on them would have been believable too.

The collector now reconciles its own counting, and when the total does not
add up it marks the affected facts `invalid` with the arithmetic in the
detail. `invalid` rather than `unknown`, because the fix is in the collector
and not in another collection.

270 tests.

---

## 0.7.0-alpha

Modernity, in the order that keeps working: fact, schema, tenant, rule.

**Breaking changes:** none.

### The facts, first

A `Modernity` collector mode reads what the product says about how a site is
built: template and configuration, master page, alternate stylesheet, the
feature identifiers enabled at web and site scope, and two page counts.

It reads nothing as "modern" or "classic". That reading is a rule's job, next
to a source.

### Then the tenant, and two rules it stopped from being wrong

**`CustomMasterUrl` is set on every site, to the default.** The tenant returned
`/_catalogs/masterpage/seattle.master` for both `MasterUrl` and
`CustomMasterUrl`. A rule checking that a custom master page is "set" would
have fired on every site in every tenant, forever, and looked plausible doing
it.

**The path carries the site.** On the root site the default master page reads
`/_catalogs/masterpage/seattle.master`; on a subsite the same default reads
`/sites/x/_catalogs/masterpage/seattle.master`. Comparing paths against a
known default would report every site that is not the root. The collector now
derives the file name, and a test pins the subsite case.

### Then the rules

| id | basis | Reads |
|---|---|---|
| `SPO-MODERN-001` | `documented-guidance` | The classic publishing feature, by the identifier Microsoft publishes |
| `SPO-MODERN-003` | `convention` | A master page that is not one of the two SharePoint provides |
| `SPO-MODERN-004` | `convention` | An alternate stylesheet loaded into every page |

The publishing identifier is quoted from Microsoft's own feature table with
the date it was checked, and lives in the rule rather than in the collector: a
GUID meaning something is a documented claim, and documented claims belong
next to their source.

### The rule that was not written

There is no rule counting classic pages. The collector reports
`in_library_not_returned_as_modern`, and the name is the point: a page can be
absent from the modern API's list for reasons other than being classic, and
this collector does not know which. Naming that count "classic pages" would be
the inference this project exists to refuse.

A test rejects any rule that reads a path called `classic_pages`.

### Also

The `list-rules` count in the tests is derived rather than pinned. It was a
literal, it broke on every rule added, and it taught nobody anything each
time.

258 tests.

---

## 0.6.1-alpha

The classification, run against 23 real lists, and corrected twice by them.

**Breaking changes:** none. `SPO-*` rules are untouched.

### What the tenant said

23 lists, 19.7 seconds, all valid against the schema. The previous run
returned 8: the collector used to skip hidden lists, and dropping that filter
found 15 more.

Every list classified. None came back `unknown`, and every `content` verdict
rests on three observed `false` values rather than on absence.

| | |
|---|---|
| `system` | 18 |
| `content` | 3 |
| `application` | 2 |

### Two corrections the data forced

**`is_application` now outranks `is_system`.** `Site Pages` and `Site Assets`
come back with both flags true. They were provisioned by the platform and they
hold the pages of the site. The original order called them plumbing and moved
a site's own pages down the report.

**A stated justification was false.** The precedence comment claimed that
"Style Library and Form Templates are catalogs that are not marked as system
lists". Style Library is `is_catalog` **and** `is_system`; Form Templates is
`is_system` and not a catalog. The order still produced the right answer for
both, which is exactly why a wrong reason written next to a right answer
survives review. It is corrected, and the real values are quoted.

### A limitation, stated rather than patched

These flags answer "who provisioned this", not "is this worth reading".
`App Packages`, the site collection app catalog, comes back as none of the
three and is therefore `content`. That is wrong in every sense except the one
that matters here: it is what the product says. The alternative is matching on
a title, and matching on a title is how a classifier starts lying in a
language it was never tested in.

### Verified on real data

A catalog carrying a scope count above the hard limit still counts in the
`Fail` total at the top of the report and prints under its own heading at the
bottom. The profile moved 18 lists down the page and removed none.

243 tests.

---

## 0.6.0-alpha

Lists get a class, profiles get to use it, and `evaluate` reads a directory.

**Breaking changes:** none.

### Classification

A collector now records what SharePoint says about a list: `IsCatalog`,
`IsSystemList`, `IsApplicationList`, `Hidden`, `BaseTemplate`. All five exist
on the CSOM type and all five are the product's own answer.

**The collector does not classify and no longer filters.** It used to skip
hidden lists, which was the collector deciding what mattered, and it decided
wrong: three of the eight it returned from a real tenant were catalogs anyway.

The classification is a derivation with one job, an order of precedence, and
it lives in one reviewable function: catalog, then system, then application,
then content. Absence of all three is `unknown` and never `content`, because a
list nobody classified is a list nobody looked at.

### Profiles set aside, they do not exclude

```yaml
set_aside_classes:
  - system
```

A set-aside resource is still collected, still evaluated, still counted in the
summary, and still printed under its own heading at the end.

The key is not called `exclude`, and a test enforces that no profile carries
one. The reason is in the test: a catalog holding 61,400 unique permission
scopes is over a hard product limit whoever created it. Under exclusion that
finding disappears. Under set-aside it appears at the bottom, counted in the
`Fail` total at the top.

### `evaluate` reads a directory

```bash
m365-governance evaluate --profile profiles/capacity.yaml --evidence evidence/
```

The report opens with what was observed, by class, and how many the profile
moved down the page:

```
5 resources observed
  application     1
  content         1
  system          3
  set aside by profile: 3, carrying 5 answers. Reported below, not removed.
```

The shape follows what was asked for rather than how many files happened to be
there: a path to a file renders one report, a path to a directory renders a
collection, and a directory with one document in it today and three tomorrow
does not change what a pipeline parses.

### Still not written

The anonymous-link expiry rule. `AnonymousLinkExpirationInDays = 0` remains
ambiguous: the tenant returned 0 on a site with sharing disabled entirely,
where 0 may simply mean not applicable. Recorded as unknown semantics until
documentation or a tenant with the setting active proves the meaning.

239 tests.

---

## 0.5.1-alpha

Validated against a live tenant, read-only. Four defects, all of them
invisible offline.

**Breaking changes:** `collect sharing` now needs `--tenant-url` as well as
`--site-url`. `SPO-SHARE-002` moves to v2.0.

### What the run found

**`SharingCapability` is not a property of a site.** `Get-PnPSite -Includes
SharingCapability` fails at the parameter set: it is a tenant property *about*
a site, read through `Get-PnPTenantSite`, which needs an administrative
connection. The mode had never worked and could not have.

**`DefaultSharingLinkType` returns `None` on a site that sets no default of
its own**, meaning it follows the tenant. The rule compared it against
`AnonymousAccess` and would have returned **pass** while knowing nothing: the
inherited default could be exactly that. There is now an
`effective_default_link_type` fact, missing when the site inherits, and the
rule returns `unknown`.

Every one of the 53 sites in the tenant reported `None`.

**The slice-to-profile pairing was wrong.** `collect sites` gathers inventory,
not owners, and against the `ownership` profile it produced 106 `unknown`
results across 53 sites. Every one honest, none useful. A test now evaluates a
slice-shaped document with the profile the slice names and fails if nothing
but `unknown` comes back.

**Nothing proved that `AnonymousLinkExpirationInDays = 0` means no expiry.**
The tenant returned 0 on a site with sharing disabled entirely, where 0 may
simply mean not applicable. The expiry rule stays unwritten.

### Confirmed against the tenant

| | |
|---|---|
| `SharingCapabilities` | `Disabled`, and the enum is the one the rule compares against |
| `SharingLinkType` | `None`, `Direct`, `Internal`, `AnonymousAccess` |
| `StorageUsageCurrent` / `StorageQuota` | both MB, `Int64`. A 25 TB quota reads as 26214400 |
| `LockState` | a string, `Unlock` |
| `GroupId` | all zeros when not group-connected, so the derivation holds |
| `PrincipalType` | `User` for a direct administrator |

63 evidence documents, all valid against the schema. None entered Git.

223 tests.

---

## 0.5.0-alpha

Four more rules, four profiles, and a `collect` command that judges nothing.

**Breaking changes:** none.

### Rules

| id | basis | Reads |
|---|---|---|
| `SPO-SITE-002` | `convention` | Whether any administrator is a person rather than a group |
| `SPO-SITE-003` | `convention` | Storage above 90 per cent of quota. The number is ours and says so |
| `SPO-SHARE-001` | `convention` | A site that permits Anyone links |
| `SPO-SHARE-002` | `documented-guidance` | The Anyone link as the site default |

The two sharing rules have different bases on purpose. Microsoft permits
Anyone links, documents them, and offers them as one of four options: judging
a site for allowing them is our position. Microsoft's own page on the default
link type says "set the default type of link to something more restrictive":
that is guidance, quoted, with the date it was checked.

The enum values were read out of the loaded PnP assemblies rather than
guessed. `ExternalUserAndGuestSharing` and `AnonymousAccess` are what the
product uses, and a rule that had guessed `Anyone` would have matched nothing
while looking correct.

### Profiles

`ownership`, `sharing` and `capacity`, each paired with the collection that
answers it. Running every rule against a sharing snapshot is not wrong and
produces four `unknown` results per site for facts nobody requested. That is
honest, and it is noise, and noise is how the one line that mattered gets
skimmed past.

A test asserts that selecting fewer rules removes `unknown` and never a
`fail`, and another that no profile carries anything beyond a selection.

### `collect`

```bash
m365-governance collect sharing --site-url ... --client-id ... --output ...
```

Four slices: `sites`, `owners`, `sharing`, `permissions`. It runs the
PowerShell collector, reports how long it took and how many documents it
wrote, and names the profile that reads them. It evaluates nothing, and a test
asserts the module cannot: it does not import the engine.

`--dry-run` prints the command and reaches no tenant.

### Evidence schema 1.2.0

An aggregate fact may carry `direct_count` and `group_count`. They answer a
different question from the total: the total asks how many administrators
there are, these ask whether any of them is a person somebody could ring.

209 tests.

---

## 0.4.1-alpha

A support link, and a boundary around it.

**Breaking changes:** none.

The link lives in three places somebody would go looking for one: a badge at
the top of the README, a Support section at the bottom, and the Sponsor button
GitHub renders from `.github/FUNDING.yml`.

It appears nowhere else, and a test enforces that. Nothing in the CLI output,
nothing in a Markdown or HTML report, nothing in a rule. A person running a
governance check is reading a finding, and that is not the moment to ask them
for anything. The HTML report is the one that matters most here: it is the
format most likely to be forwarded to somebody who never ran the tool.

---

## 0.4.0-alpha

Collector modes, and the first rules written against facts the collector did
not previously gather.

**Breaking changes:** the collector's `-Mode` parameter is mandatory. A script
calling it without one now fails instead of guessing.

### Collector

Five modes, each writing one evidence document per resource:

| Mode | Reads |
|---|---|
| `SiteOwners` | the owners of one site |
| `SiteSharing` | sharing capability, default link type and permission, anonymous link expiry |
| `List` | one list: item count and permission inheritance |
| `UniquePermissions` | every visible list on a site |
| `TenantSites` | every site the identity can enumerate |

`TenantSites` writes the enumeration caveat into every document it produces. A
delegated run does not enumerate a tenant, it enumerates what one person can
see, and the number it could not see is not knowable from inside the run.

Counting unique permission scopes is behind `-CountUniqueScopes` because it
walks every item of every list. Without it the count is reported as
`not-supported`, which is the truth about that run. A zero would have been an
invention, and every rule that needs the number returns `unknown` instead.

### Rules

| id | basis | Threshold |
|---|---|---|
| `SPO-LIST-002` | `documented-limit` | 50,000 unique permission scopes |
| `SPO-LIST-003` | `documented-guidance` | 5,000, the recommended figure |

Both read the same number and are deliberately separate. One is a ceiling the
product enforces, the other a recommendation it permits exceeding, and
collapsing them would put a performance note and a hard limit under the same
heading.

A sharing rule was **not** written. The facts are collected; classifying them
needs the enum values confirmed against a tenant that has them, and guessing
at `AnonymousAccess` versus `Anyone` would be inventing a fact to put in a
`basis`.

### A partial count is a lower bound

Evidence is monotonic: a collector that stopped at 20,000 items saw at least
what it counted. A scalar fact in `partial` state now resolves to a bound
rather than to an absence, so a list counted in part to 6,100 scopes **fails**
the 5,000 recommendation and returns **unknown** against the 50,000 ceiling.
One is proven by the bound, the other is not.

### Fixed

Three `unknown` messages claimed the evidence had not been collected. With a
partial count, or an unexpanded group, it had been: the message said "were not
collected" while the evidence line beside it read "at least 6,100". They now
say that the count does not settle the question and point at the evidence for
which case it is. `SPO-SITE-001` moves to v1.1 for it.

The `default` profile enumerated its rules, and the enumeration went stale the
first time a rule was added: two new rules were written, validated, tested,
and silently filtered out of every evaluation. A profile that means everything
now says so by not choosing.

187 tests.

---

## 0.3.0-alpha

Scope, written down, and the first change to the evidence model since it was
settled.

**Breaking changes:** none for existing documents. Every evidence file that
validated against `1.0.0` still validates.

### Scope

[docs/SCOPE.md](docs/SCOPE.md) states what this project will not do:

> This project evaluates the Microsoft 365 tenant that exists today. It does
> not infer the characteristics of an estate it has not observed.

Two modes, and **the engine never knows which one produced the evidence**.
**Live** observes Microsoft 365 directly. **Assessment** evaluates evidence
exported by something else.

The separation exists because the alternative is a tool that answers every
question and answers some of them from nothing. A destination recommendation
made against a tenant with no source inventory would have to infer the source;
it would produce an answer, the answer would be plausible, and nobody reading
it could tell which parts were observed. That is the failure this project is
built against, in its most tempting form: not a wrong answer, a confident one.

### `identity_kind: imported`

Evidence schema `1.1.0`. A third kind of provenance, for facts that were
gathered by something else:

```yaml
identity_kind: imported
import_source:
  tool: ShareGate Desktop
  version: "24.1"
  exported_at: 2026-07-14T16:41:00Z
  exported_by: migration-team@contoso.com
```

An import carries **no `scopes`**, and the schema forbids them: `scopes: []`
reads as "no permissions were needed" rather than "this does not apply", and
those are opposite claims. A live run may not carry an `import_source` for the
same reason. The two are exclusive.

Every report built from imported evidence says so, as prominently as the
delegated warning and before the first finding:

> This assessment is based on imported evidence. Collection completeness
> cannot be verified by this engine.

**`collected_at` and `import_source.exported_at` are separate on purpose.**
The first is when the facts were observed, the second when the file was
written. When they differ the report says by how much: an export produced
today from a scan that ran six weeks ago describes a tenant that no longer
exists, and the reader is the last person able to notice.

### Not done, and deliberately

No score, no rating, no stars. A summary that reads `★★★★☆` is read as "this
is fine", and the reader stops there. Every line of a summary keeps the nature
of its truth, or there is no summary.

166 tests.

---

## 0.2.1-alpha

`explain`, which was the largest gap in using the tool.

**Breaking changes:** none.

```bash
m365-governance explain unknown
m365-governance explain all
```

Each outcome states what it means, what it is not, how it aggregates, what a
pipeline does with it, and shows a line from a real report.

The "what it is not" section carries the weight. Every outcome here has a
wrong reading that is more comfortable than the right one, and `unknown` has
the most comfortable of all: that nothing was found, so nothing is wrong.

Three of the entries say something the README did not:

- an `unknown` is not the same as incomplete evidence. Incomplete evidence
  often still decides, and `unknown` is returned only when the missing part
  could change the answer;
- `invalid-evidence` differs from `unknown` by the fix. One is fixed by
  collecting again, the other by repairing the collector;
- moving from `pass` to `not-applicable` is flagged as a regression, and that
  is deliberate. It is often legitimate, and it always means an answer you had
  yesterday is gone today.

One test evaluates a fixture and compares the exit code with what `explain`
claims about it, so the text cannot drift from the behaviour it describes.

152 tests.

---

## 0.2.0-alpha

Commands, so the project can be used and not only validated. No change to the
trust model, the rules, the schemas or the engine's semantics.

**Breaking changes:** none.

### New commands

| | |
|---|---|
| `doctor` | Python, dependencies, schemas, rules, profiles, PowerShell. Reports what it found, not only whether it liked it, so a bug report carries versions |
| `list-rules` | Every rule with its basis and severity, strongest claim first |
| `show-rule ID` | One rule in full: basis, rationale, evidence, condition, all five messages, sources, and how it can pass while the problem survives |
| `stats EVIDENCE` | What a collector managed to see, before anything is evaluated. Shows a bound as a bound |
| `report RUN.json` | Re-render a stored run without evaluating it again |
| `diff BEFORE AFTER` | What moved between two runs |

`evaluate` and `report` gained `--format html`: one self-contained page, no
external requests, and no colour doing work that a word is not also doing.

### On `diff`

It reports the rule version alongside the outcome. A result that moved because
somebody edited the rule is not a result that moved because somebody removed an
owner, and a comparison that cannot tell them apart is worse than none.

`--fail-on-regression` exits non-zero when a rule leaves `pass`, and that
includes leaving it for `unknown`. Losing the answer is a regression.

It accepts a stored report or an evidence document on either side, because an
audit usually has one of each: last quarter archived, this morning collected.

### Also

- `Run.from_dict` and `Result.from_dict`, with a test that the round trip is
  lossless. A field dropped there would disappear the second time somebody
  opened the report;
- a test that the reading commands never print a verdict, and that neither
  `inspect` nor `doctor` imports the engine. A reading command that could
  evaluate is one refactor away from doing it;
- 138 tests.

---

## 0.1.0-alpha

First public release. Alpha because the rule set is two rules, not because the
engine is unfinished.

**Breaking changes:** none. There is nothing to break yet.

### What works

- a declarative rule format where every rule states what kind of claim it
  makes, and cannot be merged without saying how it can pass while the problem
  survives;
- six outcomes, with `unknown` never aggregated as a pass;
- bounded evaluation: incomplete evidence still decides when the bound settles
  the question, and returns `unknown` only when the missing part could change
  the answer;
- validation in six layers ordered by scope, each constraint owned by exactly
  one of them;
- a read-only SharePoint collector in PowerShell, with provenance, collection
  states and declared coverage;
- reports in Markdown and JSON, both carrying the evidence a finding came from
  and what it does not establish;
- 100 tests, all offline, including a sabotage per invariant.

### Rules

| id | basis | What it checks |
|---|---|---|
| `SPO-LIST-001` v2.0 | `documented-limit` | A list past 100,000 items that still inherits permissions |
| `SPO-SITE-001` v1.0 | `convention` | A site with fewer than two owners |

### Known limitations

- **Two rules.** This is a model with a working engine, not coverage.
- **Delegated identity only.** Both authentication modes see what one person
  sees, and every report says so. A tenant-wide inventory needs an application
  identity with `Sites.Read.All` and admin consent, which is not implemented.
- **No group expansion.** A group owner counts as one principal and the
  collector declares the expansion `not-attempted`, emitting a lower bound
  rather than a count it cannot prove.
- **One profile.** A second is created when a concrete rule needs to differ.
- **No source liveness checking.** Whether a source still says what a rule
  claims can only be checked by a person, and always will be.
- **SharePoint only.** Exchange, Teams and Entra collectors do not exist.

### Validated against

PnP.PowerShell 3.3.0, and one Microsoft 365 tenant, read-only, on 2026-08-06.
Both collector paths ran, produced evidence that validates against the schema,
and returned findings through the engine.

Two defects were found by that run and fixed. Neither was visible offline:
`Connect-PnPOnline` needs a client id this collector supplies explicitly, and a
CSOM property read through the context returns null without raising.

> Corrected on 2026-08-10: this entry said "since PnP 2.99". No such release
> exists — the changelog goes 2.12.0, then 3.x — and the shared PnP Management
> Shell application was removed on 9 September 2024. The entry is corrected in
> place rather than rewritten silently, because a released note that quietly
> changes its facts is worth less than one that says what it got wrong.
