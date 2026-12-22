#Requires -Version 5.1
# Public, loopback-only metadata. Never send a bearer or follow a redirect.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet("blue", "green")][string]$Slot,
    [Parameter(Mandatory)][string]$ExpectedIssuer,
    [string]$ExpectedVersion
)

$ErrorActionPreference = "Stop"
$port = if ($Slot -eq "blue") { 8041 } else { 8042 }

function Get-SlotDocument([string]$Path) {
    try {
        Invoke-RestMethod -Uri "http://127.0.0.1:$port/$Path" -TimeoutSec 4 -MaximumRedirection 0 -ErrorAction Stop
    } catch {
        throw "GATEWAY_SLOT_METADATA_UNAVAILABLE"
    }
}

if ($ExpectedIssuer -cnotmatch '^https://[A-Za-z0-9.-]+(:[0-9]+)?\z') {
    throw "GATEWAY_SLOT_INVALID_ISSUER"
}
$health = Get-SlotDocument "readyz"
if ($health.status -isnot [string] -or $health.status -cne "ready" -or
    $health.service -isnot [string] -or $health.service -cne "central-mcp-gateway" -or
    $health.runtime.version -isnot [string] -or $health.runtime.version -cnotmatch '^[0-9]+\.[0-9]+\.[0-9]+\z' -or
    ($ExpectedVersion -and $health.runtime.version -cne $ExpectedVersion)) {
    throw "GATEWAY_SLOT_NOT_READY"
}
if ($health.oauth_enabled -isnot [bool] -or !$health.oauth_enabled) {
    throw "GATEWAY_SLOT_OAUTH_DISABLED"
}
if ($health.state_backend.type -isnot [string] -or $health.state_backend.type -cne "redis" -or
    $health.state_backend.healthy -isnot [bool] -or !$health.state_backend.healthy) {
    throw "GATEWAY_SLOT_REDIS_UNAVAILABLE"
}
$discovery = Get-SlotDocument ".well-known/oauth-authorization-server"
foreach ($field in 'issuer', 'authorization_endpoint', 'token_endpoint', 'revocation_endpoint') {
    if ($discovery.$field -isnot [string]) { throw "GATEWAY_SLOT_DISCOVERY_MISMATCH" }
}
foreach ($field in 'code_challenge_methods_supported', 'token_endpoint_auth_methods_supported', 'grant_types_supported', 'scopes_supported') {
    if ($discovery.$field -isnot [array]) { throw "GATEWAY_SLOT_DISCOVERY_MISMATCH" }
}
if ($discovery.issuer -cne $ExpectedIssuer -or
    $discovery.authorization_endpoint -cne "$ExpectedIssuer/oauth/authorize" -or
    $discovery.token_endpoint -cne "$ExpectedIssuer/oauth/token" -or
    $discovery.revocation_endpoint -cne "$ExpectedIssuer/oauth/revoke" -or
    $discovery.code_challenge_methods_supported -cnotcontains "S256" -or
    $discovery.token_endpoint_auth_methods_supported -cnotcontains "client_secret_post" -or
    $discovery.grant_types_supported -cnotcontains "authorization_code" -or
    $discovery.grant_types_supported -cnotcontains "refresh_token" -or
    $discovery.scopes_supported -cnotcontains "gateway:read") {
    throw "GATEWAY_SLOT_DISCOVERY_MISMATCH"
}
$resource = Get-SlotDocument ".well-known/oauth-protected-resource/mcp"
if ($resource.resource -isnot [string] -or $resource.resource -cne "$ExpectedIssuer/mcp" -or
    $resource.authorization_servers -isnot [array] -or $resource.authorization_servers.Count -ne 1 -or
    $resource.authorization_servers -cnotcontains $ExpectedIssuer) {
    throw "GATEWAY_SLOT_RESOURCE_MISMATCH"
}
Write-Output "GATEWAY_SLOT=PASS slot=$Slot version=$($health.runtime.version) oauth=true redis=healthy"
