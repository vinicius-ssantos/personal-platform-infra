#!/usr/bin/env pwsh
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-fA-F]{32}$')][string]$AccountId,
    [string]$ExpectedTunnelName = 'personal-platform-vps',
    [string]$ExpectedHostname = 'm8-gateway.vinissiuss.io',
    [string]$ExpectedService = 'http://m8-gateway-canary.mcp.svc.cluster.local:8080',
    [string]$DeniedTunnelId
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
            $json = $response.Content.ReadAsStringAsync().GetAwaiter().GetResult() | ConvertFrom-Json -AsHashtable
            if (-not $json.success) {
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

$secureToken = $null
$token = [string]$env:CLOUDFLARE_API_TOKEN
if ([string]::IsNullOrWhiteSpace($token)) {
    $secureToken = Read-Host 'Cole o token de usuário da identidade granular (entrada oculta)' -AsSecureString
    $token = ConvertFrom-SecureInput -Value $secureToken
}
$client = [System.Net.Http.HttpClient]::new()
$client.Timeout = [TimeSpan]::FromSeconds(20)
$client.DefaultRequestHeaders.Authorization = [System.Net.Http.Headers.AuthenticationHeaderValue]::new('Bearer', $token)

try {
    $tokenVerification = Invoke-CloudflareJsonGet -Client $client -Path '/user/tokens/verify'
    if ([string]$tokenVerification.status -cne 'active') { throw 'Cloudflare user API token is not active.' }
    Write-Output 'USER_TOKEN_VERIFY=active'

    $tunnels = @(Invoke-CloudflareJsonGet -Client $client -Path "/accounts/$accountId/cfd_tunnel?is_deleted=false&per_page=100")
    $target = @($tunnels | Where-Object { $_.name -ceq $ExpectedTunnelName })
    if ($target.Count -ne 1) { throw "Expected the authorized tunnel '$ExpectedTunnelName' exactly once; found $($target.Count)." }
    Write-Output "TUNNEL_LIST=HTTP_200 visible_count=$($tunnels.Count) expected_tunnel_visible=true"

    $tunnelId = [string]$target[0].id
    $configuration = Invoke-CloudflareJsonGet -Client $client -Path "/accounts/$accountId/cfd_tunnel/$tunnelId/configurations"
    $ingress = @($configuration.config.ingress)
    $m8Rule = @($ingress | Where-Object {
        $_ -is [System.Collections.IDictionary] -and
        $_.Contains('hostname') -and
        $_['hostname'] -ceq $ExpectedHostname
    })
    $catchAll = if ($ingress.Count -gt 0) { $ingress[-1].service -ceq 'http_status:404' } else { $false }
    $serviceMatches = ($m8Rule.Count -eq 1 -and $m8Rule[0].service -ceq $ExpectedService)
    Write-Output "CONFIG_READ=HTTP_200 m8_service_matches=$($serviceMatches.ToString().ToLowerInvariant()) catch_all_404=$($catchAll.ToString().ToLowerInvariant())"
    if (-not $serviceMatches -or -not $catchAll) { throw 'Remote tunnel configuration differs from the expected M8 route; no changes were made.' }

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

    $finalConfiguration = Invoke-CloudflareJsonGet -Client $client -Path "/accounts/$accountId/cfd_tunnel/$tunnelId/configurations"
    $finalIngress = @($finalConfiguration.config.ingress)
    $finalM8Rule = @($finalIngress | Where-Object {
        $_ -is [System.Collections.IDictionary] -and
        $_.Contains('hostname') -and
        $_['hostname'] -ceq $ExpectedHostname
    })
    $finalCatchAll = if ($finalIngress.Count -gt 0) { $finalIngress[-1].service -ceq 'http_status:404' } else { $false }
    $finalServiceMatches = ($finalM8Rule.Count -eq 1 -and $finalM8Rule[0].service -ceq $ExpectedService)
    Write-Output "ROUTE_READBACK=m8_service_matches=$($finalServiceMatches.ToString().ToLowerInvariant()) catch_all_404=$($finalCatchAll.ToString().ToLowerInvariant()); no writes were sent"
    if (-not $finalServiceMatches -or -not $finalCatchAll) { throw 'Final route readback differs from the expected M8 route.' }
}
finally {
    $client.Dispose()
    $token = $null
    if ($secureToken) { $secureToken.Dispose() }
}
