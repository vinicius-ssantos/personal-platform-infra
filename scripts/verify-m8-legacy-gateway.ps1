#!/usr/bin/env pwsh
[CmdletBinding()]
param(
    [Parameter(Mandatory)][uri]$BaseUrl,
    [string]$ExpectedM8Hostname = 'm8-gateway.vinissiuss.io'
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Stop-Preflight {
    param([Parameter(Mandatory)][string]$Reason)
    Write-Output "LEGACY_GATEWAY_PREFLIGHT=BLOCKED reason=$Reason"
    exit 1
}

if ($BaseUrl.Scheme -cne 'https' -or
    -not [string]::IsNullOrWhiteSpace($BaseUrl.UserInfo) -or
    -not [string]::IsNullOrWhiteSpace($BaseUrl.Query) -or
    -not [string]::IsNullOrWhiteSpace($BaseUrl.Fragment) -or
    $BaseUrl.AbsolutePath -notin @('', '/')) {
    Stop-Preflight -Reason 'base_url_must_be_https_origin_without_credentials_or_path'
}

$origin = $BaseUrl.GetLeftPart([UriPartial]::Authority).TrimEnd('/')
if ($BaseUrl.Host -ceq $ExpectedM8Hostname) {
    Stop-Preflight -Reason 'legacy_origin_must_not_be_the_m8_origin'
}

try {
    $headers = @{
        Accept = 'application/json'
        'ngrok-skip-browser-warning' = 'true'
    }
    $healthResponse = Invoke-WebRequest -Uri "$origin/healthz" -Method Get -TimeoutSec 12 -SkipHttpErrorCheck -Headers $headers
    $metadataResponse = Invoke-WebRequest -Uri "$origin/.well-known/oauth-authorization-server" -Method Get -TimeoutSec 12 -SkipHttpErrorCheck -Headers $headers
}
catch {
    Stop-Preflight -Reason 'https_probe_failed'
}

if ([int]$healthResponse.StatusCode -ne 200) {
    Stop-Preflight -Reason "health_http_$([int]$healthResponse.StatusCode)"
}
if ([int]$metadataResponse.StatusCode -ne 200) {
    Stop-Preflight -Reason "oauth_metadata_http_$([int]$metadataResponse.StatusCode)"
}

try {
    $metadata = $metadataResponse.Content | ConvertFrom-Json -ErrorAction Stop
}
catch {
    Stop-Preflight -Reason 'oauth_metadata_not_json'
}

$authorizationExpected = "$origin/oauth/authorize"
$tokenExpected = "$origin/oauth/token"
$codeSupported = @($metadata.response_types_supported) -contains 'code'
$refreshSupported = @($metadata.grant_types_supported) -contains 'refresh_token'
$pkceSupported = @($metadata.code_challenge_methods_supported) -contains 'S256'

if ($metadata.issuer -cne $origin) {
    Stop-Preflight -Reason 'issuer_does_not_match_legacy_origin'
}
if ($metadata.authorization_endpoint -cne $authorizationExpected -or $metadata.token_endpoint -cne $tokenExpected) {
    Stop-Preflight -Reason 'oauth_endpoints_do_not_match_legacy_origin'
}
if (-not $codeSupported -or -not $refreshSupported -or -not $pkceSupported) {
    Stop-Preflight -Reason 'authorization_code_refresh_and_pkce_s256_required'
}

Write-Output 'LEGACY_GATEWAY_PREFLIGHT=PASS health_http_200=true'
Write-Output "LEGACY_OAUTH_METADATA=PASS issuer_matches=true authorization_code=$($codeSupported.ToString().ToLowerInvariant()) refresh_token=$($refreshSupported.ToString().ToLowerInvariant()) pkce_s256=$($pkceSupported.ToString().ToLowerInvariant())"
Write-Output 'NOTE=Public health/discovery only; this does not prove client reauthorization or failback permission.'
