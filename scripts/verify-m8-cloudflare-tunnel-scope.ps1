#!/usr/bin/env pwsh
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F]{32}$')][string]$AccountId,
    [string]$ExpectedTunnelName = 'personal-platform-vps',
    [string]$ExpectedHostname = 'm8-gateway.vinissiuss.io',
    [string]$ExpectedService = 'http://m8-gateway-canary.mcp.svc.cluster.local:8080',
    [string]$DeniedTunnelId,
    [switch]$RouteOnly
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function ConvertFrom-SecureInput {
    param([Parameter(Mandatory)][securestring]$Value)
    $pointer = [IntPtr]::Zero
    try {
        $pointer = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Value)
        [Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer)
    }
    finally {
        if ($pointer -ne [IntPtr]::Zero) {
            [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer)
        }
    }
}

function Invoke-CloudflareJsonGet {
    param(
        [Parameter(Mandatory)][System.Net.Http.HttpClient]$Client,
        [Parameter(Mandatory)][string]$Path
    )

    $request = [System.Net.Http.HttpRequestMessage]::new([System.Net.Http.HttpMethod]::Get, "https://api.cloudflare.com/client/v4$Path")
    try {
        $response = $Client.SendAsync($request, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
        try {
            $status = [int]$response.StatusCode
            if (-not $response.IsSuccessStatusCode) {
                throw "Cloudflare GET failed with HTTP $status. Response body was not displayed."
            }
            try { $json = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult() | ConvertFrom-Json -AsHashtable }
            catch { throw 'Cloudflare returned invalid JSON. Body omitted.' }
            if ($json -isnot [System.Collections.IDictionary] -or $json['success'] -isnot [bool] -or !$json['success']) {
                throw "Cloudflare GET returned an unsuccessful envelope (HTTP $status). Response body was not displayed."
            }
            return $json.result
        }
        finally { $response.Dispose() }
    }
    finally { $request.Dispose() }
}

function Invoke-TunnelTokenPermissionProbe {
    param(
        [Parameter(Mandatory)][System.Net.Http.HttpClient]$Client,
        [Parameter(Mandatory)][string]$Path
    )

    $request = [System.Net.Http.HttpRequestMessage]::new([System.Net.Http.HttpMethod]::Get, "https://api.cloudflare.com/client/v4$Path")
    try {
        # This endpoint requires Tunnel Write. Do not read the response body: a 200
        # response contains a cloudflared connector token. Dispose it immediately.
        $response = $Client.SendAsync($request, [System.Net.Http.HttpCompletionOption]::ResponseHeadersRead).GetAwaiter().GetResult()
        try { return [int]$response.StatusCode }
        finally { $response.Dispose() }
    }
    finally { $request.Dispose() }
}

function Get-M8TunnelSnapshot {
    param([Parameter(Mandatory)][System.Net.Http.HttpClient]$Client)

    $tunnels = @(Invoke-CloudflareJsonGet -Client $Client -Path "/accounts/$AccountId/cfd_tunnel?is_deleted=false&per_page=100")
    $target = @($tunnels | Where-Object { $_.name -ceq $ExpectedTunnelName })
    if ($target.Count -ne 1 -or $target[0].id -isnot [string] -or
        $target[0].id -cnotmatch '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z') {
        throw 'M8_ROUTE_TUNNEL_NOT_UNIQUE'
    }
    $tunnelId = $target[0].id
    $configuration = Invoke-CloudflareJsonGet -Client $Client -Path "/accounts/$AccountId/cfd_tunnel/$tunnelId/configurations"
    # Observed 2026-12-22. Review any changed identity or version in a PR before accepting it.
    $expected = @{
        ExpectedTunnelName = $ExpectedTunnelName
        ExpectedTunnelIdHash = '90a8a6d6ac64db61cdfdacdbd15d95498c7c6a922edfe6b24f8b80ad07c0a218'
        ExpectedVersion = 14
        ExpectedHostname = $ExpectedHostname
        ExpectedService = $ExpectedService
    }
    & (Join-Path $PSScriptRoot 'assert-m8-cloudflare-route.ps1') -Tunnel $target[0] -Configuration $configuration @expected
    return $tunnelId
}

if ($RouteOnly -and $DeniedTunnelId) { throw 'M8_ROUTE_UNEXPECTED_PERMISSION_PROBE' }
$secureToken = $null
$token = [string]$env:CLOUDFLARE_API_TOKEN
if ([string]::IsNullOrWhiteSpace($token)) {
    if ($RouteOnly) { throw 'M8_ROUTE_CREDENTIAL_MISSING' }
    $secureToken = Read-Host 'Cole o token de usuário da identidade granular (entrada oculta)' -AsSecureString
    $token = ConvertFrom-SecureInput -Value $secureToken
}
$handler = [System.Net.Http.HttpClientHandler]::new()
$handler.AllowAutoRedirect = $false
$client = [System.Net.Http.HttpClient]::new($handler)
$client.Timeout = [TimeSpan]::FromSeconds(20)
$client.DefaultRequestHeaders.Authorization = [System.Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer', $token)

try {
    $tokenVerification = Invoke-CloudflareJsonGet -Client $client -Path '/user/tokens/verify'
    if ([string]$tokenVerification.status -cne 'active') { throw 'Cloudflare user API token is not active.' }
    Write-Output 'USER_TOKEN_VERIFY=active'

    $tunnelId = Get-M8TunnelSnapshot -Client $client
    Write-Output 'CONFIG_READ=HTTP_200 m8_service_matches=true catch_all_404=true version=14'

    if (-not $RouteOnly) {
        $permissionStatus = Invoke-TunnelTokenPermissionProbe -Client $client -Path "/accounts/$accountId/cfd_tunnel/$tunnelId/token"
        Write-Output "TUNNEL_WRITE_PERMISSION_PROBE=HTTP_$permissionStatus response_body=discarded"
        if ($permissionStatus -ne 200) { throw "Tunnel Write permission probe did not return HTTP 200 (received $permissionStatus)." }

        if ([string]::IsNullOrWhiteSpace($DeniedTunnelId)) {
            Write-Output 'SCOPE_NEGATIVE=NOT_TESTED (no second tunnel id supplied; account currently has one tunnel)'
        }
        else {
            if ($DeniedTunnelId -notmatch '^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$') {
                throw 'DeniedTunnelId must be a UUID independently verified as a real, different tunnel.'
            }
            if ($DeniedTunnelId -ceq $tunnelId) { throw 'DeniedTunnelId must not be the authorized M8 tunnel.' }
            $deniedStatus = $null
            try {
                $null = Invoke-CloudflareJsonGet -Client $client -Path "/accounts/$accountId/cfd_tunnel/$DeniedTunnelId"
                $deniedStatus = 200
            }
            catch {
                if ($_.Exception.Message -match 'HTTP (\d{3})') { $deniedStatus = [int]$Matches[1] }
                else { throw }
            }
            Write-Output "OTHER_TUNNEL_PROBE=HTTP_$deniedStatus (expected 401, 403, or 404)"
            if ($deniedStatus -notin @(401, 403, 404)) { throw 'The supplied other-tunnel probe was not denied.' }
        }
    }

    $finalId = Get-M8TunnelSnapshot -Client $client
    if ($finalId -cne $tunnelId) { throw 'M8_ROUTE_WRONG_TUNNEL' }
    Write-Output 'ROUTE_READBACK=m8_service_matches=true catch_all_404=true version=14 writes=0'
}
finally {
    $client.Dispose()
    $token = $null
    if ($secureToken) { $secureToken.Dispose() }
}
