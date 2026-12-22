# Validate a complete GET snapshot. This file has no transport or credential access.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][System.Collections.IDictionary]$Tunnel,
    [Parameter(Mandatory)][System.Collections.IDictionary]$Configuration,
    [Parameter(Mandatory)][string]$ExpectedTunnelName,
    [Parameter(Mandatory)][ValidatePattern('^[0-9a-f]{64}$')][string]$ExpectedTunnelIdHash,
    [Parameter(Mandatory)][ValidateRange(1,2147483647)][int]$ExpectedVersion,
    [Parameter(Mandatory)][string]$ExpectedHostname,
    [Parameter(Mandatory)][string]$ExpectedService
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Assert-ExactKeys($Object, [string[]]$Names) {
    if ($Object -isnot [System.Collections.IDictionary] -or $Object.Count -ne $Names.Count) {
        throw 'M8_ROUTE_UNREVIEWED_FIELDS'
    }
    foreach ($key in $Names) {
        if ($Object.Keys -cnotcontains $key) { throw 'M8_ROUTE_UNREVIEWED_FIELDS' }
    }
}

if ($Tunnel['id'] -isnot [string] -or
    $Tunnel['id'] -cnotmatch '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\z' -or
    $Tunnel['name'] -isnot [string] -or $Tunnel['name'] -cne $ExpectedTunnelName) {
    throw 'M8_ROUTE_WRONG_TUNNEL'
}
$hash = [System.Security.Cryptography.SHA256]::Create()
try {
    $bytes = $hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($Tunnel['id']))
    $identity = [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
}
finally { $hash.Dispose() }
if ($identity -cne $ExpectedTunnelIdHash -or
    $Configuration['tunnel_id'] -isnot [string] -or $Configuration['tunnel_id'] -cne $Tunnel['id']) {
    throw 'M8_ROUTE_WRONG_TUNNEL'
}
if ($Tunnel['status'] -isnot [string] -or $Tunnel['status'] -cne 'healthy' -or
    $Tunnel['remote_config'] -isnot [bool] -or !$Tunnel['remote_config'] -or
    $Tunnel['config_src'] -isnot [string] -or $Tunnel['config_src'] -cne 'cloudflare' -or
    $Configuration['source'] -isnot [string] -or $Configuration['source'] -cne 'cloudflare') {
    throw 'M8_ROUTE_UNHEALTHY_OR_UNMANAGED'
}
$version = $Configuration['version']
if (($version -isnot [int] -and $version -isnot [long]) -or $version -ne $ExpectedVersion) {
    throw 'M8_ROUTE_VERSION_DRIFT'
}
$config = $Configuration['config']
Assert-ExactKeys $config @('ingress', 'warp-routing')
$warp = $config['warp-routing']
Assert-ExactKeys $warp @('enabled')
if ($warp['enabled'] -isnot [bool] -or $warp['enabled']) { throw 'M8_ROUTE_WARP_DRIFT' }
$rules = $config['ingress']
if ($rules -isnot [array] -or $rules.Count -ne 2) { throw 'M8_ROUTE_RULE_COUNT' }
Assert-ExactKeys $rules[0] @('hostname', 'service')
Assert-ExactKeys $rules[1] @('service')
if ($rules[0]['hostname'] -isnot [string] -or $rules[0]['hostname'] -cne $ExpectedHostname -or
    $rules[0]['service'] -isnot [string] -or $rules[0]['service'] -cne $ExpectedService -or
    $rules[1]['service'] -isnot [string] -or $rules[1]['service'] -cne 'http_status:404') {
    throw 'M8_ROUTE_DESTINATION_DRIFT'
}
