<#
.SYNOPSIS
    Collects SharePoint Online facts and emits normalised evidence JSON.

.DESCRIPTION
    The entry point. It orchestrates and does not collect: connect, select a
    slice, call one function from modules/, emit JSON. The engineering standard
    for every PowerShell file here is one document, and it is not this header:
    docs/POWERSHELL-STANDARDS.md.

    Read-only. Nothing under collectors/ has a write path: no Set-, New-,
    Remove-, Add-, Grant- or Revoke- cmdlet is called against a tenant, and CI
    proves it by parsing every file in the tree and failing on any mutating
    verb. Every file, because naming one path was true while there was one
    file and would have gone on passing while proving nothing about the rest.

    It returns what it observed. It never returns is_compliant, risk, score or
    a recommended action, because a collector that judges has made the rule
    unreviewable: the judgement moves out of a reviewable diff and into code.

    Every fact carries a collection state. A fact it could not read says so,
    with a reason. It never returns an empty list in place of an error, and it
    never presents a truncated response as a complete one.

    Validated against PnP.PowerShell 3.3.0 and run read-only against a live
    tenant. The engine, schemas, CLI and test suite do not depend on this
    script: they run offline against fixtures.

.PARAMETER Mode
    What to collect. One evidence document is written per resource, so a mode
    that reads many resources writes many files into -OutputPath.

      SiteOwners         the owners of one site
      SiteSharing        the sharing configuration of one site. Needs -TenantUrl
                         as well as -SiteUrl: sharing settings are a tenant
                         property about a site, not a site property
      List               one list: item count and permission inheritance
      UniquePermissions  every list on a site, hidden ones included
      TenantSites        every site this identity can enumerate
      HubSites           the sites registered as hubs, and how each is set
      SiteSharingAll     what every enumerated site permits, read site by site
      SiteOwnersAll      who administers every enumerated site, read site by site
      SiteGuestsAll      which guest accounts each enumerated site has met
      Modernity          how one site is built: template, branding, publishing
                         features, and how many of its pages are modern
      SpfxCatalog        what is in an app catalog. Cheap: one call
      SpfxPages          which components are on which pages. Expensive: it
                         opens every page, so it is opt-in and declares what
                         it managed to inspect
      Activity           when a person last changed something on a site, and
                         whether the site is in a state where nobody could
      Classification     the sensitivity label and classification on a site,
                         and whether they can be resolved to a name

.PARAMETER SiteUrl
    The site to inspect. Required by every mode except TenantSites.

.PARAMETER TenantUrl
    The admin centre, https://<tenant>-admin.sharepoint.com. TenantSites only.

.PARAMETER OutputPath
    A file for the single-resource modes, a directory for the rest.

.PARAMETER ClientId
    The application (client) id of an Entra ID app registration.

    Required by this script, and it is the thing that breaks a first run.
    PnP.PowerShell removed its own multi-tenant application in 2.12.0 — the
    release notes give the reason as the deprecation and shutdown of the PnP
    Management Shell — so a connection with no client id anywhere fails before
    it reaches the network: "Please specify a valid client id for an Entra ID
    App Registration".

    The module itself does not demand it on every call: it accepts a default,
    configured by a cmdlet or by an environment variable, and the article below
    names both. This script is NOT naming that cmdlet, because a read-only
    collector is checked for mutating verbs by a regex, and a regex cannot tell
    a mention from a call — loosening it to allow one is how a real write slips
    in.

    It asks for the id explicitly anyway: evidence has to say which identity
    observed it, and a value read from an ambient environment variable is one
    nobody can name afterwards.

    Sources, both checked 2026-08-09:
    https://github.com/pnp/powershell/blob/dev/CHANGELOG.md
    https://pnp.github.io/powershell/articles/defaultclientid.html
    Verified against 3.3.0.

.PARAMETER DeviceLogin
    Authenticate with a device code instead of opening a browser.

.PARAMETER CountUniqueScopes
    UniquePermissions only. Walk the items of each list to count unique
    permission scopes.

    Off by default because it is the expensive part: it reads every item of
    every list. With it off the count is reported as `not-supported`, which is
    the truth about this run rather than a zero, and a rule that needs the
    number returns `unknown`.

.PARAMETER MaxPages
    SpfxPages only. Stop after this many pages. Reaching it produces partial
    coverage, stated in the evidence, and never a count presented as complete.

.PARAMETER ModifiedSince
    SpfxPages only. Skip pages the library says were last modified before this
    date. A page skipped this way is not a page without components: it is a
    page nobody looked at, and the coverage block says how many.

.PARAMETER MaxItemsPerList
    The cap on that walk. Reaching it produces `partial` and a lower bound,
    never a number presented as complete.

.EXAMPLE
    ./Get-SpoEvidence.ps1 -Mode TenantSites `
        -TenantUrl https://contoso-admin.sharepoint.com `
        -ClientId 00000000-0000-0000-0000-000000000000 `
        -OutputPath ./evidence/sites/

.EXAMPLE
    ./Get-SpoEvidence.ps1 -Mode UniquePermissions `
        -SiteUrl https://contoso.sharepoint.com/sites/Finance `
        -ClientId 00000000-0000-0000-0000-000000000000 `
        -CountUniqueScopes -OutputPath ./evidence/lists/

.NOTES
    Depends on PnP.PowerShell 3.x. Verified against 3.3.0:

      Connect-PnPOnline           -Url, -Interactive, -DeviceLogin, -ClientId
      Get-PnPWeb, Get-PnPSite, Get-PnPTenantSite
      Get-PnPSiteCollectionAdmin  Microsoft.SharePoint.Client.User
                                  LoginName (String), PrincipalType (enum)
      Get-PnPList                 Microsoft.SharePoint.Client.List
                                  ItemCount (Int32),
                                  HasUniqueRoleAssignments (Boolean)
      Get-PnPListItem             for the scope walk, paged

    HasUniqueRoleAssignments is not loaded by default and is requested through
    -Includes. ItemCount comes back without asking.

    IDENTITY. Both -Interactive and -DeviceLogin are delegated: the run sees
    what the signed-in person sees, and the evidence records that so no report
    built from it reads as a statement about the whole tenant. TenantSites
    enumerates what the identity can enumerate, which for a delegated run is
    not the tenant, and every document it writes says so in its coverage.

    The token is not persisted between runs unless the operator asked: a
    collector that leaves a reusable token on disk has widened the blast
    radius of the machine it runs on, and that is a decision for whoever
    operates it, not a default. -PersistLogin is that decision, it is accepted
    only in the Connect mode, and `m365g login` is the one caller that passes
    it. A later delegated run for the same tenant and application registration
    then signs in from the operating system's protected storage. The Logout
    mode removes it again.

    Group expansion is NOT attempted. A group owner is one principal and may
    be forty people, so the script emits expansion_complete = false and a
    minimum_count rather than a count it cannot prove.
#>

# PSAvoidUsingPlainTextForPassword matches on the parameter NAME, and it is
# right to: a `[string] $...Password...` is nearly always a secret in the clear.
# `-CertificatePasswordEnv` is the opposite. It takes the NAME of an
# environment variable, and taking a SecureString instead would mean the caller
# had the plain value in their own shell first, which is the thing this avoids.
[Diagnostics.CodeAnalysis.SuppressMessageAttribute(
    'PSAvoidUsingPlainTextForPassword', 'CertificatePasswordEnv',
    Justification = 'The value is the name of an environment variable, not a password.')]
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('Connect', 'Logout', 'SiteOwners', 'SiteSharing', 'TenantSharing', 'List', 'UniquePermissions', 'TenantSites', 'Modernity', 'Customization', 'SpfxCatalog', 'SpfxPages', 'Activity', 'Classification', 'Agents', 'BrandCenter', 'HubSites', 'SiteSharingAll', 'SiteOwnersAll', 'SiteGuestsAll')]
    [string] $Mode,

    # Not mandatory, because `Connect` writes no evidence and demanding a path
    # it will never use would be asking for a lie. Checked in the body instead,
    # where the mode is known.
    [Parameter()]
    [string] $OutputPath,

    [Parameter(Mandatory = $true)]
    [string] $ClientId,

    [Parameter()]
    [string] $SiteUrl,

    [Parameter()]
    [string] $TenantUrl,

    [Parameter()]
    [string] $ListTitle,

    [Parameter()]
    [switch] $DeviceLogin,

    # KEEP THE DELEGATED SIGN-IN FOR LATER RUNS. The operator's explicit choice
    # and never a default; refused outside the Connect mode and with a
    # certificate, which signs in by itself and leaves nothing to keep.
    [Parameter()]
    [switch] $PersistLogin,

    # APP-ONLY WITH A CERTIFICATE. The other authentication mode, and the one
    # an unattended run needs. Exclusive with -DeviceLogin; see Connection.psm1.
    [Parameter()]
    [string] $CertificatePath,

    [Parameter()]
    [string] $TenantId,

    # The NAME of an environment variable holding the password, never the
    # password. A value here would be in the shell history and in the process
    # list; the name is not a secret and the variable is read in this process.
    [Parameter()]
    [string] $CertificatePasswordEnv,

    [Parameter()]
    [switch] $CountUniqueScopes,

    [Parameter()]
    [int] $MaxItemsPerList = 20000,

    [Parameter()]
    [int] $MaxPages = 100,

    [Parameter()]
    [datetime] $ModifiedSince
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

$CollectorVersion = '0.3.0'
$CollectorName = 'spo-collector'

# --- modules ----------------------------------------------------------------
#
# The engineering standard for every PowerShell file in this repository is one
# document: docs/POWERSHELL-STANDARDS.md. This file orchestrates and does not
# collect: connect, select a slice, call one function, emit JSON.
#
# Evidence first, because every other module imports it.

$Modules = Join-Path $PSScriptRoot 'modules'
foreach ($module in @('Evidence', 'Connection', 'Sites', 'Sharing', 'Permissions',
        'Modernity', 'Customization', 'Activity', 'Classification', 'Spfx', 'Agents', 'BrandCenter', 'Hubs', 'SiteGuests')) {
    Import-Module (Join-Path $Modules "$module.psm1") -Force
}

# --- resolve the address, which needs no session -----------------------------
#
# Before the sign-in, and printed whatever the sign-in does. Which directory
# owns an address is answerable from public discovery; which directory a session
# operates in is not, and running them in this order is what keeps the two
# apart in the output as well as in the code.

if ($Mode -eq 'Connect') {
    $addressUrl = if ($TenantUrl) { $TenantUrl } else { $SiteUrl }
    $resolved = Resolve-TenantAddress -Url $addressUrl
    Write-Host ('RESOLVED ' + ($resolved | ConvertTo-Json -Depth 4 -Compress))
}

# --- connect (read-only) -----------------------------------------------------

# Read where a function can carry the analyzer's exception: a script body
# cannot, and the conversion needs one. See Connection.psm1.
# The identity is decided by HOW the connection is made, once, before it is
# made. It used to be derived after the Connect mode had already returned, so
# `Get-ConnectionFacts` reported a hardcoded 'delegated' and a run holding a
# certificate described itself as a person.
$identityKind = if ($CertificatePath) { 'application' } else { 'delegated' }
$identityMethod = if ($CertificatePath) { 'certificate' }
elseif ($DeviceLogin) { 'device-code' }
else { 'interactive' }

$certificatePassword = Read-CertificatePassword -VariableName $CertificatePasswordEnv

if ($PersistLogin -and $Mode -ne 'Connect') {
    throw "-PersistLogin is accepted in the Connect mode only: a collection never decides to keep a sign-in."
}
if (($PersistLogin -or $Mode -eq 'Logout') -and $CertificatePath) {
    throw 'A certificate signs in by itself: there is no persisted sign-in to keep or to remove.'
}

$TenantHost = Connect-Collector -Mode $Mode -ClientId $ClientId -SiteUrl $SiteUrl `
    -TenantUrl $TenantUrl -DeviceLogin:$DeviceLogin -PersistLogin:$PersistLogin `
    -CertificatePath $CertificatePath -TenantId $TenantId `
    -CertificatePassword $certificatePassword

# --- log out ------------------------------------------------------------------
#
# The sign-in library removes a persisted sign-in only through a connection it
# holds, so this mode opens one from the stored sign-in and closes it clearing
# what was kept. It reads nothing from the tenant and writes no evidence.
if ($Mode -eq 'Logout') {
    Disconnect-PnPOnline -ClearPersistedLogin
    Write-Host ('LOGOUT ' + ([ordered]@{ cleared = $true; host = $TenantHost } | ConvertTo-Json -Compress))
    return
}

# --- connect only ------------------------------------------------------------
#
# The mode that answers "can this application registration reach this tenant,
# and as whom". It writes nothing and returns before evidence exists, because
# there is none: a connection is not an observation about a resource.
#
# The line is prefixed so a caller can find it in a stream that also carries
# whatever PnP.PowerShell printed on the way, including a device code somebody
# has to read.
if ($Mode -eq 'Connect') {
    # AUTHORIZATION IS A SECOND QUESTION AND IT IS ASKED SEPARATELY. Signing in
    # proves who you are; one read proves what you may see. Emitted on its own
    # line so that a session which opened and then could not read anything
    # cannot be reported as a working connection.
    #
    # A SIGN-IN THAT IS NOT REPORTED IS NOT KEPT. With -PersistLogin the library
    # stores the sign-in the moment it opens, before anything below has run. If
    # this mode then fails, the caller records no session and says nothing was
    # kept, so the stored sign-in is removed here, through the session that
    # still holds it, before the failure is passed on. Found on the first live
    # login on PnP.PowerShell 3.4.1, which signed in and then failed below.
    try {
        $access = Test-CollectorAuthorization -SiteUrl $SiteUrl
        Write-Host ('AUTHORIZATION ' + ($access | ConvertTo-Json -Depth 4 -Compress))

        $facts = Get-ConnectionFacts -TenantHost $TenantHost `
            -IdentityKind $identityKind -IdentityMethod $identityMethod
        Write-Host ('CONNECTION ' + ($facts | ConvertTo-Json -Depth 4 -Compress))
    }
    catch {
        if ($PersistLogin) {
            try { Disconnect-PnPOnline -ClearPersistedLogin } catch { Write-Verbose 'no session to clear' }
        }
        throw
    }
    return
}

if (-not $OutputPath) {
    throw "Mode $Mode writes evidence and needs -OutputPath."
}

# The session is open by now, so every document says what it was granted, read
# from the session's own token by the same function the connect check uses.
Initialize-Evidence -CollectorName $CollectorName `
    -CollectorVersion $CollectorVersion -TenantHost $TenantHost `
    -IdentityKind $identityKind -IdentityMethod $identityMethod -ClientId $ClientId `
    -Scopes (Get-SessionGrant).scopes


# --- collect -----------------------------------------------------------------

switch ($Mode) {

    'SiteOwners' {
        # Get-PnPWeb, not $context.Web. The context hands back a CSOM object
        # whose properties are not loaded, so reading .Title through it returns
        # $null without raising anything. Found by running against a real
        # tenant; the schema rejected the null, which is what it is there for.
        $web = Get-PnPWeb
        $result = Get-OwnerFacts
        $unavailable = [ordered]@{}
        $completed = @('owners')
        if ($null -ne $result.unavailable) {
            $unavailable['owners'] = $result.unavailable
            $completed = @()
        }
        Write-Evidence -Path $OutputPath -Evidence (New-Evidence `
                -Resource ([ordered]@{
                    workload = 'sharepoint'; type = 'site'
                    native_id = $SiteUrl
                    tenant = (New-TenantIdentity)
                    scope = 'collection'; parent = [ordered]@{ workload = 'sharepoint'; type = 'tenant'; native_id = $TenantHost }
                    display_name = [string] $web.Title; url = $SiteUrl
                }) `
                -Facts $result.facts -Requested @('owners') `
                -Completed $completed -Unavailable $unavailable)
    }

    'TenantSharing' {
        # One resource, not one per site. The tenant is what every site
        # inherits from when it sets nothing of its own.
        $tenant = Get-PnPTenant
        Write-Evidence -Path $OutputPath -Evidence (New-Evidence `
                -Resource ([ordered]@{
                    workload = 'sharepoint'; type = 'tenant'
                    native_id = $TenantHost
                    tenant = (New-TenantIdentity)
                    scope = 'tenant'; parent = $null
                    display_name = $TenantUrl; url = $TenantUrl
                }) `
                -Facts (Get-TenantSharingFacts -Tenant $tenant) `
                -Requested @('tenant_sharing') -Completed @('tenant_sharing') `
                -Unavailable ([ordered]@{}) `
                -SourceApi 'PnP.PowerShell / SharePoint Admin')
    }

    'BrandCenter' {
        # ONE RESOURCE: THE TENANT. Microsoft states the SharePoint brand
        # centre "currently only allows one brand center for your
        # organization" and creates it "in the primary geo of a tenant", so a
        # per-site shape would be inventing a plurality the product does not
        # have.
        Write-Evidence -Path $OutputPath -Evidence (New-Evidence `
                -Resource ([ordered]@{
                    workload = 'sharepoint'; type = 'tenant'
                    native_id = $TenantHost
                    tenant = (New-TenantIdentity)
                    scope = 'tenant'; parent = $null
                    display_name = $TenantUrl; url = $TenantUrl
                }) `
                -Facts (Get-BrandCenterFacts) `
                -Requested @('brand_center') -Completed @('brand_center') `
                -Unavailable ([ordered]@{}) `
                -SourceApi 'PnP.PowerShell / SharePoint Admin')
    }

    'SiteSharing' {
        # Get-PnPTenantSite, not Get-PnPSite. SharingCapability is not a
        # property of the site: it is a tenant property about the site, and
        # -Includes on Get-PnPSite rejects it outright. Found by running this
        # against a real tenant, which is the only way it could have been
        # found: the name existed, the type existed, and the call failed at
        # the parameter set.
        #
        # The consequence is that this slice needs an administrative
        # connection. It is not a site-level read and pretending otherwise
        # would have produced a mode that only ever failed.
        $site = Get-PnPTenantSite -Identity $SiteUrl
        Write-Evidence -Path $OutputPath -Evidence (New-Evidence `
                -Resource ([ordered]@{
                    workload = 'sharepoint'; type = 'site'
                    native_id = $SiteUrl
                    tenant = (New-TenantIdentity)
                    scope = 'collection'; parent = [ordered]@{ workload = 'sharepoint'; type = 'tenant'; native_id = $TenantHost }
                    display_name = [string] $site.Title; url = $SiteUrl
                }) `
                -Facts (Get-SharingFacts -Site $site) -Requested @('sharing') `
                -Completed @('sharing') -Unavailable ([ordered]@{}) `
                -SourceApi 'PnP.PowerShell / SharePoint Admin')
    }

    'List' {
        $list = Get-PnPList -Identity $ListTitle -Includes HasUniqueRoleAssignments, `
            IsSystemList, IsCatalog, IsApplicationList, BaseTemplate, Hidden
        Write-Evidence -Path $OutputPath -Evidence (New-Evidence `
                -Resource ([ordered]@{
                    workload = 'sharepoint'; type = 'list'
                    native_id = "$SiteUrl::$ListTitle"
                    tenant = (New-TenantIdentity)
                    scope = 'container'; parent = [ordered]@{ workload = 'sharepoint'; type = 'site'; native_id = $SiteUrl }
                    display_name = $ListTitle; url = $SiteUrl
                }) `
                -Facts (Get-ListPermissionFacts -List $list `
                        -CountUniqueScopes:$CountUniqueScopes `
                        -MaxItemsPerList $MaxItemsPerList) `
                -Requested @('items', 'permissions') `
                -Completed @('items', 'permissions') -Unavailable ([ordered]@{}))
    }

    'UniquePermissions' {
        # Every list, including hidden ones. The filter that used to be here
        # was the collector deciding what mattered, and it decided wrong: a
        # hidden library is still a library, and three of the eight it did
        # return were catalogs anyway. Relevance is the profile's job, and it
        # separates rather than drops.
        $lists = @(Get-PnPList -Includes HasUniqueRoleAssignments, IsSystemList, `
                IsCatalog, IsApplicationList, BaseTemplate, Hidden)
        Write-Host "$($lists.Count) lists"
        foreach ($list in $lists) {
            Write-Evidence -Path $OutputPath -Name "$($TenantHost)-$($list.Title)" `
                -Evidence (New-Evidence `
                    -Resource ([ordered]@{
                        workload = 'sharepoint'; type = 'list'
                        native_id = "$SiteUrl::$($list.Title)"
                        tenant = (New-TenantIdentity)
                        scope = 'container'; parent = [ordered]@{ workload = 'sharepoint'; type = 'site'; native_id = $SiteUrl }
                        display_name = [string] $list.Title; url = $SiteUrl
                    }) `
                    -Facts (Get-ListPermissionFacts -List $list `
                        -CountUniqueScopes:$CountUniqueScopes `
                        -MaxItemsPerList $MaxItemsPerList) `
                    -Requested @('items', 'permissions') `
                    -Completed @('items', 'permissions') -Unavailable ([ordered]@{}))
        }
    }

    'Modernity' {
        $web = Get-PnPWeb -Includes WebTemplate, Configuration, MasterUrl, `
            CustomMasterUrl, AlternateCssUrl
        Write-Evidence -Path $OutputPath -Evidence (New-Evidence `
                -Resource ([ordered]@{
                    workload = 'sharepoint'; type = 'site'
                    native_id = $SiteUrl
                    tenant = (New-TenantIdentity)
                    scope = 'collection'; parent = [ordered]@{ workload = 'sharepoint'; type = 'tenant'; native_id = $TenantHost }
                    display_name = [string] $web.Title; url = $SiteUrl
                }) `
                -Facts (Get-ModernityFacts -Web $web) `
                -Requested @('web', 'pages') -Completed @('web', 'pages') `
                -Unavailable ([ordered]@{}))
    }

    'Customization' {
        # WHAT SURFACES ARE OBSERVABLE, NOT WHETHER THE SITE IS SAFE. The
        # tenant-scoped site is passed when this run has one, because
        # `DenyAddAndCustomizePages` is returned by that read and by no other;
        # where it is absent the fact records that nobody looked rather than
        # that nothing was set.
        #
        # A FAILED READ KEEPS ITS ERROR. It was caught and dropped, so a
        # refused read was written as one this run never made, and the facet
        # as completed (found 2026-12-26). The error record now reaches the
        # fact, which keeps its state, and the coverage, which says partial.
        $web = Get-PnPWeb
        $tenantSite = $null
        $tenantSiteError = $null
        try { $tenantSite = Get-PnPTenantSite -Identity $SiteUrl -ErrorAction Stop }
        catch { $tenantSiteError = $_ }
        if ($null -eq $tenantSite -and $null -eq $tenantSiteError) {
            $tenantSiteError = "Get-PnPTenantSite returned no record for $SiteUrl."
        }
        $coverage = Resolve-TenantRecordCoverage -Facet 'customization' `
            -TenantSite $tenantSite -TenantSiteError $tenantSiteError

        Write-Evidence -Path $OutputPath -Evidence (New-Evidence `
                -Resource ([ordered]@{
                    workload = 'sharepoint'; type = 'site'
                    native_id = $SiteUrl
                    tenant = (New-TenantIdentity)
                    scope = 'collection'; parent = [ordered]@{ workload = 'sharepoint'; type = 'tenant'; native_id = $TenantHost }
                    display_name = [string] $web.Title; url = $SiteUrl
                }) `
                -Facts (Get-CustomizationFacts -Web $web -TenantSite $tenantSite `
                        -TenantSiteError $tenantSiteError) `
                -Requested @('customization') -Completed $coverage.completed `
                -Unavailable $coverage.unavailable)
    }

    'Classification' {
        $web = Get-PnPWeb
        $site = Get-PnPSite -Includes SensitivityLabelId, SensitivityLabelInfo, Classification, GroupId
        Write-Evidence -Path $OutputPath -Evidence (New-Evidence `
                -Resource ([ordered]@{
                    workload = 'sharepoint'; type = 'site'
                    native_id = $SiteUrl
                    tenant = (New-TenantIdentity)
                    scope = 'collection'; parent = [ordered]@{ workload = 'sharepoint'; type = 'tenant'; native_id = $TenantHost }
                    display_name = [string] $web.Title; url = $SiteUrl
                }) `
                -Facts (Get-ClassificationFacts -Site $site) `
                -Requested @('classification') -Completed @('classification') `
                -Unavailable ([ordered]@{}))
    }

    'Activity' {
        $web = Get-PnPWeb -Includes LastItemModifiedDate, LastItemUserModifiedDate, Created
        $tenantSite = $null
        $tenantSiteError = 'It was not requested: -TenantUrl was not given.'
        if ($TenantUrl) {
            try { $tenantSite = Get-PnPTenantSite -Identity $SiteUrl }
            catch {
                $tenantSite = $null
                # The record, not its message: the state of the failure is in
                # it, and a refusal passed as text was written as `missing`.
                $tenantSiteError = $_
            }
        }
        $coverage = Resolve-TenantRecordCoverage -Facet 'activity' `
            -TenantSite $tenantSite -TenantSiteError $tenantSiteError
        Write-Evidence -Path $OutputPath -Evidence (New-Evidence `
                -Resource ([ordered]@{
                    workload = 'sharepoint'; type = 'site'
                    native_id = $SiteUrl
                    tenant = (New-TenantIdentity)
                    scope = 'collection'; parent = [ordered]@{ workload = 'sharepoint'; type = 'tenant'; native_id = $TenantHost }
                    display_name = [string] $web.Title; url = $SiteUrl
                }) `
                -Facts (Get-ActivityFacts -Web $web -TenantSite $tenantSite `
                        -TenantSiteError $tenantSiteError) `
                -Requested @('activity') -Completed $coverage.completed `
                -Unavailable $coverage.unavailable)
    }

    'Agents' {
        # Agents are files in the Site Assets library, so this is a site read
        # and not an admin centre one. Whatever this identity cannot open does
        # not appear, which is why coverage says `partial` rather than letting
        # the count pass for a complete one.
        $web = Get-PnPWeb
        $facts = Get-AgentFacts
        $nota = New-Unavailable -State 'partial' -Detail (
            'Agents are files, so this is what the running identity can see ' +
            'in this site collection. A site with no agents and a site this ' +
            'identity cannot open return the same empty result.')
        Write-Evidence -Path $OutputPath -Evidence (New-Evidence `
                -Resource ([ordered]@{
                    workload = 'sharepoint'; type = 'site'
                    native_id = $SiteUrl
                    tenant = (New-TenantIdentity)
                    scope = 'collection'; parent = [ordered]@{ workload = 'sharepoint'; type = 'tenant'; native_id = $TenantHost }
                    display_name = [string] $web.Title; url = $SiteUrl
                }) `
                -Facts $facts -Requested @('agents', 'enumeration') `
                -Completed @('agents') `
                -Unavailable ([ordered]@{ enumeration = $nota }))
    }

    'SpfxCatalog' {
        $scope = if ($TenantUrl) { 'Tenant' } else { 'Site' }
        $web = Get-PnPWeb
        Write-Evidence -Path $OutputPath -Evidence (New-Evidence `
                -Resource ([ordered]@{
                    workload = 'sharepoint'; type = 'site'
                    native_id = $SiteUrl
                    tenant = (New-TenantIdentity)
                    scope = 'collection'; parent = [ordered]@{ workload = 'sharepoint'; type = 'tenant'; native_id = $TenantHost }
                    display_name = [string] $web.Title; url = $SiteUrl
                }) `
                -Facts (Get-SpfxCatalogFacts -Scope $scope) `
                -Requested @('spfx') -Completed @('spfx') -Unavailable ([ordered]@{}))
    }

    'SpfxPages' {
        $web = Get-PnPWeb
        Write-Evidence -Path $OutputPath -Evidence (New-Evidence `
                -Resource ([ordered]@{
                    workload = 'sharepoint'; type = 'site'
                    native_id = $SiteUrl
                    tenant = (New-TenantIdentity)
                    scope = 'collection'; parent = [ordered]@{ workload = 'sharepoint'; type = 'tenant'; native_id = $TenantHost }
                    display_name = [string] $web.Title; url = $SiteUrl
                }) `
                -Facts (Get-SpfxPageFacts -MaxPages $MaxPages `
                        -ModifiedSince $ModifiedSince) `
                -Requested @('spfx', 'pages') -Completed @('spfx', 'pages') `
                -Unavailable ([ordered]@{}))
    }

    'TenantSites' {
        # What this identity can enumerate. For a delegated run that is not the
        # tenant, and every document says so in its coverage rather than
        # letting a report imply completeness.
        $sites = @(Get-PnPTenantSite)
        Write-Host "$($sites.Count) sites enumerated by this identity"
        # THE SENTENCE SAID `delegated` WHATEVER RAN IT. An application identity
        # collected eleven sites and the coverage detail called it delegated,
        # two lines from a provenance block correctly recording `application`
        # and `certificate`. One document, two answers to the same question,
        # and the wrong one is the half a person reads.
        $note = New-Unavailable -State 'partial' -Detail (
            "Enumerated $($sites.Count) sites with $(if ($identityKind -eq 'application') { 'an application' } else { 'a delegated' }) identity. Sites " +
            'this identity cannot see are absent from this run, and their ' +
            'number is not knowable from here.')
        foreach ($tenantSite in $sites) {
            Write-Evidence -Path $OutputPath -Name $tenantSite.Url `
                -Evidence (New-Evidence `
                    -Resource ([ordered]@{
                        workload = 'sharepoint'; type = 'site'
                        native_id = [string] $tenantSite.Url
                        tenant = (New-TenantIdentity)
                        scope = 'collection'; parent = [ordered]@{ workload = 'sharepoint'; type = 'tenant'; native_id = $TenantHost }
                        display_name = [string] $tenantSite.Title
                        url = [string] $tenantSite.Url
                    }) `
                    -Facts (Get-SiteInventoryFacts -TenantSite $tenantSite) `
                    -Requested @('site', 'enumeration') -Completed @('site') `
                    -Unavailable ([ordered]@{ enumeration = $note }) `
                    -SourceApi 'PnP.PowerShell / SharePoint Admin')
        }
    }

    'SiteGuestsAll' {
        # THE SAME SHAPE AS SiteOwnersAll, AND FOR THE SAME REASON: only the
        # site holds its own list of users. Each site is opened as the
        # identity already signed in, no site is dropped, and a site that
        # will not open or will not answer gets a document saying so. A list
        # that came back with no guest in it is an observed zero; a list that
        # did not come back is not.
        $sites = @(Get-PnPTenantSite)
        Write-Host "$($sites.Count) sites enumerated by this identity"
        $note = New-Unavailable -State 'partial' -Detail (
            "Enumerated $($sites.Count) sites with $(if ($identityKind -eq 'application') { 'an application' } else { 'a delegated' }) identity. Sites " +
            'this identity cannot see are absent from this run, and their ' +
            'number is not knowable from here.')
        $read = 0
        foreach ($listed in $sites) {
            $url = [string] $listed.Url
            $resource = [ordered]@{
                workload = 'sharepoint'; type = 'site'
                native_id = $url
                tenant = (New-TenantIdentity)
                scope = 'collection'; parent = [ordered]@{ workload = 'sharepoint'; type = 'tenant'; native_id = $TenantHost }
                display_name = [string] $listed.Title
                url = $url
            }
            try {
                Connect-CollectorSite -Url $url
                $result = Get-SiteGuestFacts
            }
            catch {
                $state = Resolve-FailureState $_
                $result = @{
                    facts       = @{ site_guests = [ordered]@{
                            guests = New-AbsentFact -State $state -Detail $_.Exception.Message
                        }
                    }
                    unavailable = New-Unavailable -State $state -Detail $_.Exception.Message
                }
            }
            $unavailable = [ordered]@{ enumeration = $note }
            $completed = @('site_guests')
            if ($null -ne $result.unavailable) {
                $unavailable['site_guests'] = $result.unavailable
                $completed = @()
            }
            else { $read++ }
            Write-Evidence -Path $OutputPath -Name $url -Evidence (New-Evidence `
                    -Resource $resource `
                    -Facts $result.facts -Requested @('site_guests', 'enumeration') `
                    -Completed $completed -Unavailable $unavailable)
        }
        Write-Host "$read of $($sites.Count) sites returned their list of users"
    }

    'SiteOwnersAll' {
        # ENUMERATE THROUGH THE ADMINISTRATION SURFACE, THEN OPEN EACH SITE.
        # Who administers a site is answered by the site and by nothing else,
        # so each one is opened as the identity already signed in, by the same
        # method (Connect-CollectorSite takes no identity of its own).
        #
        # NO SITE IS DROPPED AND NO REFUSAL IS AN EMPTY LIST. A site that will
        # not open, or will not say who administers it, gets a document whose
        # owners fact carries the state. Get-OwnerFacts already refuses to
        # publish an empty answer as a site with no administrators.
        $sites = @(Get-PnPTenantSite)
        Write-Host "$($sites.Count) sites enumerated by this identity"
        $note = New-Unavailable -State 'partial' -Detail (
            "Enumerated $($sites.Count) sites with $(if ($identityKind -eq 'application') { 'an application' } else { 'a delegated' }) identity. Sites " +
            'this identity cannot see are absent from this run, and their ' +
            'number is not knowable from here.')
        $read = 0
        foreach ($listed in $sites) {
            $url = [string] $listed.Url
            $resource = [ordered]@{
                workload = 'sharepoint'; type = 'site'
                native_id = $url
                tenant = (New-TenantIdentity)
                scope = 'collection'; parent = [ordered]@{ workload = 'sharepoint'; type = 'tenant'; native_id = $TenantHost }
                display_name = [string] $listed.Title
                url = $url
            }
            try {
                Connect-CollectorSite -Url $url
                $result = Get-OwnerFacts
            }
            catch {
                $state = Resolve-FailureState $_
                $result = @{
                    facts       = @{ owners = New-AbsentFact -State $state -Detail $_.Exception.Message }
                    unavailable = New-Unavailable -State $state -Detail $_.Exception.Message
                }
            }
            $unavailable = [ordered]@{ enumeration = $note }
            $completed = @('owners')
            if ($null -ne $result.unavailable) {
                $unavailable['owners'] = $result.unavailable
                $completed = @()
            }
            else { $read++ }
            Write-Evidence -Path $OutputPath -Name $url -Evidence (New-Evidence `
                    -Resource $resource `
                    -Facts $result.facts -Requested @('owners', 'enumeration') `
                    -Completed $completed -Unavailable $unavailable)
        }
        Write-Host "$read of $($sites.Count) sites said who administers them"
    }

    'SiteSharingAll' {
        # ENUMERATE, THEN READ EACH SITE BY ITS ADDRESS. The enumeration cannot
        # carry this: Microsoft documents that a filtered enumeration does not
        # populate SharingCapability and may return a default, and it was
        # reproduced here (Sites.psm1). So the enumeration supplies the
        # addresses and nothing else, and every value comes from the identity
        # path, one call per site.
        #
        # NO SITE IS DROPPED. A site whose own read fails still gets a document,
        # with the area unavailable and the collector's state for why: a refusal
        # on one site is a fact about that site, and a list that silently lost
        # it would read as a tenant with one site fewer.
        $sites = @(Get-PnPTenantSite)
        Write-Host "$($sites.Count) sites enumerated by this identity"
        $note = New-Unavailable -State 'partial' -Detail (
            "Enumerated $($sites.Count) sites with $(if ($identityKind -eq 'application') { 'an application' } else { 'a delegated' }) identity. Sites " +
            'this identity cannot see are absent from this run, and their ' +
            'number is not knowable from here.')
        $read = 0
        foreach ($listed in $sites) {
            $url = [string] $listed.Url
            $resource = [ordered]@{
                workload = 'sharepoint'; type = 'site'
                native_id = $url
                tenant = (New-TenantIdentity)
                scope = 'collection'; parent = [ordered]@{ workload = 'sharepoint'; type = 'tenant'; native_id = $TenantHost }
                display_name = [string] $listed.Title
                url = $url
            }
            try {
                $site = Get-PnPTenantSite -Identity $url
                Write-Evidence -Path $OutputPath -Name $url -Evidence (New-Evidence `
                        -Resource $resource `
                        -Facts (Get-SharingFacts -Site $site) `
                        -Requested @('sharing', 'enumeration') -Completed @('sharing') `
                        -Unavailable ([ordered]@{ enumeration = $note }) `
                        -SourceApi 'PnP.PowerShell / SharePoint Admin')
                $read++
            }
            catch {
                # The fact a rule reads is present and says why it has no
                # value, so the rule answers `unknown` from the collector's own
                # state instead of from an absence it would have to interpret.
                $state = Resolve-FailureState $_
                $why = New-Unavailable -State $state -Detail $_.Exception.Message
                $absent = [ordered]@{ sharing = [ordered]@{
                        capability = New-AbsentFact -State $state -Detail $_.Exception.Message
                    }
                }
                Write-Evidence -Path $OutputPath -Name $url -Evidence (New-Evidence `
                        -Resource $resource `
                        -Facts $absent `
                        -Requested @('sharing', 'enumeration') -Completed @() `
                        -Unavailable ([ordered]@{ sharing = $why; enumeration = $note }) `
                        -SourceApi 'PnP.PowerShell / SharePoint Admin')
            }
        }
        Write-Host "$read of $($sites.Count) sites read by their own address"
    }

    'HubSites' {
        # THE TENANT FIRST, THEN ONE DOCUMENT PER HUB. A tenant with no hub
        # would otherwise write nothing, and a run that wrote nothing cannot be
        # told from a run that read nothing: the tenant document carries the
        # count, so zero is an observation with a place to live.
        $hubs = @(Get-PnPHubSite)
        Write-Host "$($hubs.Count) hub sites registered in this tenant"
        Write-Evidence -Path $OutputPath -Name $TenantUrl `
            -Evidence (New-Evidence `
                -Resource ([ordered]@{
                    workload = 'sharepoint'; type = 'tenant'
                    native_id = $TenantHost
                    tenant = (New-TenantIdentity)
                    scope = 'tenant'; parent = $null
                    display_name = $TenantUrl; url = $TenantUrl
                }) `
                -Facts (Get-HubPopulationFacts -Count $hubs.Count) `
                -Requested @('hubs') -Completed @('hubs') `
                -Unavailable ([ordered]@{}) `
                -SourceApi 'PnP.PowerShell / SharePoint Admin')
        foreach ($hub in $hubs) {
            Write-Evidence -Path $OutputPath -Name ([string] $hub.SiteUrl) `
                -Evidence (New-Evidence `
                    -Resource ([ordered]@{
                        workload = 'sharepoint'; type = 'site'
                        native_id = [string] $hub.SiteUrl
                        tenant = (New-TenantIdentity)
                        scope = 'collection'; parent = [ordered]@{ workload = 'sharepoint'; type = 'tenant'; native_id = $TenantHost }
                        display_name = [string] $hub.Title
                        url = [string] $hub.SiteUrl
                    }) `
                    -Facts (Get-HubFacts -Hub $hub) `
                    -Requested @('hub') -Completed @('hub') `
                    -Unavailable ([ordered]@{}) `
                    -SourceApi 'PnP.PowerShell / SharePoint Admin')
        }
    }
}

Write-Host 'Done.'
