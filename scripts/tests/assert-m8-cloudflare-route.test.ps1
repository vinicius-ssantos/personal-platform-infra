# Offline snapshots only. No client, API credential or route provider is constructed.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$validator = Join-Path $PSScriptRoot '../assert-m8-cloudflare-route.ps1'
$testId = '00000000-0000-4000-8000-100000000001'
$hash = [System.Security.Cryptography.SHA256]::Create()
try {
    $bytes = $hash.ComputeHash([Text.Encoding]::UTF8.GetBytes($testId))
    $testHash = [BitConverter]::ToString($bytes).Replace('-', '').ToLowerInvariant()
}
finally { $hash.Dispose() }
$expected = @{
    ExpectedTunnelName = 'test-tunnel'
    ExpectedTunnelIdHash = $testHash
    ExpectedVersion = 14
    ExpectedHostname = 'gateway.example.test'
    ExpectedService = 'http://canary.example.test:8080'
}

function New-RouteFixture {
    return @{
        Tunnel = @{
            id = $testId
            name = $expected.ExpectedTunnelName
            status = 'healthy'
            remote_config = $true
            config_src = 'cloudflare'
        }
        Configuration = @{
            source = 'cloudflare'
            tunnel_id = $testId
            version = [long]14
            config = @{
                ingress = @(
                    @{ hostname = $expected.ExpectedHostname; service = $expected.ExpectedService }
                    @{ service = 'http_status:404' }
                )
                'warp-routing' = @{enabled = $false}
            }
        }
    }
}

$valid = New-RouteFixture
& $validator @valid @expected
$cases = [ordered]@{
    'replacement' = { $t.id = '00000000-0000-4000-8000-100000000002'; $c.tunnel_id = $t.id }
    'configuration from other tunnel' = { $c.tunnel_id = '00000000-0000-4000-8000-100000000002' }
    'name' = { $t.name = 'other' }
    'missing id' = { $t.Remove('id') }
    'unhealthy' = { $t.status = 'degraded' }
    'local management' = { $t.remote_config = $false }
    'wrong source' = { $t.config_src = 'local' }
    'missing source' = { $c.Remove('source') }
    'version advanced with same destination' = { $c.version = 15 }
    'version rollback' = { $c.version = 13 }
    'invalid version type' = { $c.version = '14' }
    'omitted version' = { $c.Remove('version') }
    'warp enabled' = { $c.config['warp-routing'].enabled = $true }
    'warp string' = { $c.config['warp-routing'].enabled = 'false' }
    'unreviewed origin defaults' = { $c.config.originRequest = @{other='sensitive-fixture'} }
    'extra rule' = { $c.config.ingress = @(@{service='other'}) + $c.config.ingress }
    'no catchall' = { $c.config.ingress = @($rules[0]) }
    'shadowing rule' = { $c.config.ingress = @($rules[1], $rules[0]) }
    'wrong host' = { $rules[0].hostname = '*.example.test' }
    'path filter' = { $rules[0].path = '/mcp' }
    'origin override' = { $rules[0].originRequest = @{} }
    'case changed' = { $rules[0].service = 'http://CANARY.example.test:8080' }
    'destination changed' = { $rules[0].service = 'http://legacy.example.test:8080' }
    'array instead of destination' = { $rules[0].service = @($expected.ExpectedService) }
    'conditional catchall' = { $rules[1].hostname = $expected.ExpectedHostname }
    'wrong catchall' = { $rules[1].service = 'http_status:200' }
}
foreach ($case in $cases.Keys) {
    $snapshot = New-RouteFixture
    $t = $snapshot.Tunnel
    $c = $snapshot.Configuration
    $rules = $c.config.ingress
    & $cases[$case]
    $blocked = $false
    try { & $validator @snapshot @expected }
    catch {
        if ($_.Exception.Message -cnotmatch '^M8_ROUTE_[A-Z_]+$') { throw "Unexpected diagnostic for $case" }
        $blocked = $true
    }
    if (!$blocked) { throw "Accepted drift in $case" }
}
Write-Output "M8_ROUTE_FIXTURES=PASS valid=1 rejected=$($cases.Count)"
