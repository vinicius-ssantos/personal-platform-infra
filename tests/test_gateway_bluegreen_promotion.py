"""Exercise the local slot controller against simulated Docker and public metadata."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

HARNESS = r"""
$ErrorActionPreference = 'Stop'
$env:LOCALAPPDATA = $PSScriptRoot
$slotPath = Join-Path $PSScriptRoot "personal-platform/gateway-slot.json"
$issuer = "https://legacy.example.test"
$id = 'sha256:' + ('a' * 64)
function docker {
    if ($scenario.StartsWith('pin')) {
        if ($args[0] -cne 'inspect' -or $args[-1] -cne 'compose-central-mcp-gateway-green-1') { throw 'unexpected Docker operation' }
        $global:LASTEXITCODE = 0
        $global:reads++
        $actualId = $id
        $boundIp = '127.0.0.1'
        $boundPort = '8042'
        $health = 'healthy'
        if ($scenario -eq 'pinImage' -or ($scenario -eq 'pinRace' -and $global:reads -eq 2)) { $actualId = 'sha256:' + ('b' * 64) }
        if ($scenario -eq 'pinAddress') { $boundIp = '0.0.0.0' }
        if ($scenario -eq 'pinPort') { $boundPort = '8041' }
        if ($scenario -eq 'pinHealth') { $health = 'unhealthy' }
        $ports = @(@{HostIp=$boundIp;HostPort=$boundPort})
        if ($scenario -eq 'pinDuplicate') { $ports += @{HostIp='::';HostPort=$boundPort} }
        $json = @{'8080/tcp'=$ports} | ConvertTo-Json -Depth 4 -Compress
        return "$actualId $health $json"
    }
    if ($args[0] -ne 'compose' -or $args[-1] -ne 'central-mcp-gateway-green') { throw 'unexpected compose call' }
    $global:LASTEXITCODE = 0
}
function Invoke-WebRequest {
    param([string]$Uri, [switch]$UseBasicParsing, [int]$TimeoutSec, [int]$MaximumRedirection)
    if ($Uri -cne "http://127.0.0.1:8042/readyz") { throw 'unexpected readiness URI' }
    return @{StatusCode=200}
}
function Invoke-RestMethod {
    param([string]$Uri, [int]$TimeoutSec, [int]$MaximumRedirection)
    if ($MaximumRedirection -ne 0) { throw 'redirects forbidden' }
    if ($Uri -ceq "http://127.0.0.1:8041/.well-known/oauth-authorization-server") {
        return @{issuer=$issuer}
    }
    if ($Uri -ceq "http://127.0.0.1:8042/readyz") {
        $health = @{
            status='ready'; service='central-mcp-gateway'; runtime=@{version='0.55.0'}
            oauth_enabled=$true; state_backend=@{type='redis'; healthy=$true}
        }
        switch ($scenario) {
            'disabled' { $health.oauth_enabled=$false; $health.state_backend.type='memory' }
            'string' { $health.oauth_enabled='true' }
            'memory' { $health.state_backend.type='memory' }
            'redis' { $health.state_backend.healthy=$false }
            'version' { $health.runtime.version='0.46.3' }
        }
        return $health
    }
    if ($Uri -ceq "http://127.0.0.1:8042/.well-known/oauth-authorization-server") {
        $metadata = @{
            issuer=$issuer; authorization_endpoint="$issuer/oauth/authorize"
            token_endpoint="$issuer/oauth/token"; revocation_endpoint="$issuer/oauth/revoke"
            code_challenge_methods_supported=@('S256'); token_endpoint_auth_methods_supported=@('client_secret_post')
            grant_types_supported=@('authorization_code','refresh_token'); scopes_supported=@('gateway:read')
        }
        switch ($scenario) {
            'missing' { throw 'synthetic-sensitive-body' }
            'issuer' { $metadata.issuer='https://other.example.test' }
            'array' { $metadata.issuer=@($issuer) }
            'scalar' { $metadata.scopes_supported='gateway:read' }
            'endpoint' { $metadata.token_endpoint='https://other.example.test/oauth/token' }
            'pkce' { $metadata.code_challenge_methods_supported=@('plain') }
            'refresh' { $metadata.grant_types_supported=@('authorization_code') }
            'method' { $metadata.token_endpoint_auth_methods_supported=@('none') }
        }
        return $metadata
    }
    if ($Uri -ceq "http://127.0.0.1:8042/.well-known/oauth-protected-resource/mcp") {
        if ($scenario -eq 'concurrent') { Set-Content -LiteralPath $slotPath -Value '{"slot":"legacy"}' -Encoding ascii }
        if ($scenario -eq 'resource') { return @{resource="$issuer/other";authorization_servers=@($issuer)} }
        return @{resource="$issuer/mcp";authorization_servers=@($issuer)}
    }
    throw 'unexpected metadata URI'
}
$cases = [ordered]@{
    disabled='OAUTH_DISABLED'; string='OAUTH_DISABLED'; memory='REDIS_UNAVAILABLE'
    redis='REDIS_UNAVAILABLE'; version='NOT_READY'; missing='METADATA_UNAVAILABLE'
    issuer='DISCOVERY_MISMATCH'; endpoint='DISCOVERY_MISMATCH'; pkce='DISCOVERY_MISMATCH'
    refresh='DISCOVERY_MISMATCH'; method='DISCOVERY_MISMATCH'; resource='RESOURCE_MISMATCH'
    concurrent='CHANGED'; valid='PASS'; array='DISCOVERY_MISMATCH'; scalar='DISCOVERY_MISMATCH'
    pinValid='PASS'; pinImage='RUNNING_IMAGE_MISMATCH'; pinRace='RUNNING_IMAGE_MISMATCH'
    pinAddress='BINDING_MISMATCH'; pinPort='BINDING_MISMATCH'; pinDuplicate='BINDING_MISMATCH'
    pinHealth='RUNNING_IMAGE_MISMATCH'; pinMissing='PIN_REQUIRED'
}
foreach ($scenario in $cases.Keys) {
    Set-Content -LiteralPath $slotPath -Value '{"slot":"blue"}' -Encoding ascii
    $result = 'PASS'
    $global:reads = 0
    try {
        if ($scenario -eq 'pinMissing') {
            & $env:M8_PROMOTER -Target green -RunningImageId $id
        } elseif ($scenario.StartsWith('pin')) {
            & $env:M8_PROMOTER -Target green -RunningImageId $id -ExpectedIssuer $issuer -ExpectedVersion '0.55.0'
        } else {
            & $env:M8_PROMOTER -Target green -EnvFile (Join-Path $PSScriptRoot 'fixture.txt') -ExpectedVersion '0.55.0'
        }
    } catch {
        $result = $_.Exception.Message -creplace '^GATEWAY_SLOT_', ''
    }
    $after = (Get-Content -LiteralPath $slotPath -Raw | ConvertFrom-Json).slot
    $expected = switch ($scenario) { 'valid' {'green'} 'pinValid' {'green'} 'concurrent' {'legacy'} default {'blue'} }
    if ($scenario -eq 'pinValid' -and $global:reads -ne 2) { throw 'missing image recheck' }
    if ($after -cne $expected -or $result -cne $cases[$scenario]) {
        throw "Unexpected outcome in case $scenario ($result, slot $after)"
    }
    Write-Output "CASE_PASS=$scenario"
}
"""


class GatewaySlotPromotion(unittest.TestCase):
    def test_candidate_is_checked_before_selection(self):
        shell = shutil.which("powershell.exe") if os.name == "nt" else shutil.which("pwsh")
        self.assertTrue(shell, "PowerShell required for the promotion guard")
        with tempfile.TemporaryDirectory(prefix="m8-slot-") as tmp:
            folder = Path(tmp)
            (folder / "personal-platform").mkdir()
            (folder / "fixture.txt").touch()
            mock = folder / "case.ps1"
            mock.write_text(HARNESS, encoding="utf-8")
            result = subprocess.run(
                [shell, "-NoProfile", "-File", str(mock)],
                cwd=folder, timeout=30, capture_output=True, text=True,
                env={**os.environ, "M8_PROMOTER": str(ROOT / "scripts/gateway-bluegreen-promote.ps1")},
            )
            self.assertNotIn("synthetic-sensitive-body", result.stderr + result.stdout)
            self.assertEqual(result.returncode, 0, result.stderr[-650:])
            self.assertEqual(result.stdout.count("CASE_PASS="), 24)
