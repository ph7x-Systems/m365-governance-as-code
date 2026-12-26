<#
    .SYNOPSIS
    The organisation an Exchange Online application sign-in names.

    .DESCRIPTION
    Microsoft documents `Connect-ExchangeOnline -Organization`, for
    certificate-based and managed identity connections, as taking "the primary
    .onmicrosoft.com domain of the organization", and no other value:

        https://learn.microsoft.com/powershell/module/exchangepowershell/connect-exchangeonline

    The collector passed its -TenantHost instead. That is the SharePoint
    address the evidence is filed under, and it names no Exchange organisation.
    A directory id is not documented for this parameter either: it is
    documented for -DelegatedOrganization, which is a different one. So a value
    that is not the domain is refused here, before any sign-in, rather than
    tried against a tenant. The engine refuses it too, before starting this
    process.

    The engineering standard for every file here is one document:
    docs/POWERSHELL-STANDARDS.md
#>
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-ExchangeOrganization {
    <#
        .SYNOPSIS
        The -Organization value for an application sign-in, or a refusal.
    #>
    [CmdletBinding()]
    [OutputType([string])]
    param([Parameter()] [string] $TenantId)

    $value = "$TenantId".Trim()
    if ($value -notmatch '^[^\s./\\]+\.onmicrosoft\.com$') {
        throw ("Exchange Online names the organisation of an application sign-in by its " +
            "primary .onmicrosoft.com domain, and -TenantId '$value' is not one. " +
            'Pass that domain, for example contoso.onmicrosoft.com.')
    }
    return $value
}

Export-ModuleMember -Function Get-ExchangeOrganization
