param(
    [Parameter(Mandatory)][ValidateSet("blue", "green")]
    [string]$Target,
    [string]$EnvFile = ".env",
    [string]$ExpectedIssuer,
    [string]$ExpectedVersion,
    [ValidatePattern('^sha256:[a-f0-9]{64}$')]
    [string]$RunningImageId
)

$ErrorActionPreference = "Stop"
$Target = $Target.ToLowerInvariant()
$root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $root

if ($RunningImageId -and (!$ExpectedIssuer -or !$ExpectedVersion)) {
    throw "GATEWAY_SLOT_PIN_REQUIRED"
}
if (!$RunningImageId -and -not (Test-Path -LiteralPath $EnvFile)) {
    throw "Missing $EnvFile. The deployment controller never creates or prints environment values."
}

$stateDirectory = Join-Path $env:LOCALAPPDATA "personal-platform"
$statePath = Join-Path $stateDirectory "gateway-slot.json"
$selection = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
if ($selection.slot -isnot [string] -or $selection.slot -cnotin @("blue", "green", "legacy") -or $selection.slot -eq $Target) {
    throw "GATEWAY_SLOT_UNEXPECTED_SELECTION"
}
if (!$ExpectedIssuer) {
    # Use the active issuer by default. Recovery can pin it independently
    # when the current slot cannot serve discovery.
    $sourcePort = @{ blue = 8041; green = 8042; legacy = 8040 }[$selection.slot]
    try {
        $source = Invoke-RestMethod -Uri "http://127.0.0.1:$sourcePort/.well-known/oauth-authorization-server" -TimeoutSec 4 -MaximumRedirection 0
        $ExpectedIssuer = $source.issuer
    } catch {
        throw "GATEWAY_SLOT_SOURCE_UNAVAILABLE"
    }
}
if ($ExpectedIssuer -isnot [string] -or $ExpectedIssuer -cnotmatch '^https://[A-Za-z0-9.-]+(:[0-9]+)?\z') {
    throw "GATEWAY_SLOT_INVALID_ISSUER"
}
$service = "central-mcp-gateway-$Target"
$port = if ($Target -eq "blue") { 8041 } else { 8042 }
$compose = @("compose", "--env-file", $EnvFile, "-f", "compose/docker-compose.yml", "--profile", "gateway", "--profile", "github", "--profile", "repo-research")

function Assert-RunningImage {
    $format = '{{.Image}} {{.State.Health.Status}} {{json .NetworkSettings.Ports}}'
    $observed = & docker inspect --type container --format $format "compose-$service-1"
    if ($LASTEXITCODE -ne 0 -or $observed -isnot [string] -or
        $observed -cnotmatch "^$RunningImageId healthy (\{.*\})\z") {
        throw "GATEWAY_SLOT_RUNNING_IMAGE_MISMATCH"
    }
    $bindings = ($Matches[1] | ConvertFrom-Json).'8080/tcp'
    if ($bindings -isnot [array] -or $bindings.Count -ne 1 -or
        $bindings[0].HostIp -cne '127.0.0.1' -or $bindings[0].HostPort -cne "$port") {
        throw "GATEWAY_SLOT_BINDING_MISMATCH"
    }
}
if ($RunningImageId) {
    Assert-RunningImage
} else {
    & docker @compose pull $service
    if ($LASTEXITCODE -ne 0) { throw "Unable to pull $service" }
    & docker @compose up -d --wait $service
    if ($LASTEXITCODE -ne 0) { throw "Unable to start $service" }
}

$deadline = (Get-Date).AddSeconds(60)
do {
    try {
        $ready = Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:$port/readyz" -TimeoutSec 3 -MaximumRedirection 0
        if ($ready.StatusCode -eq 200) { break }
    } catch {}
    Start-Sleep -Seconds 1
} while ((Get-Date) -lt $deadline)
if (-not $ready -or $ready.StatusCode -ne 200) { throw "$service did not become ready" }

& (Join-Path $PSScriptRoot "verify-gateway-oauth-slot.ps1") -Slot $Target -ExpectedIssuer $ExpectedIssuer -ExpectedVersion $ExpectedVersion
# Serialize final read and replacement between cooperating local controllers.
$lock = [IO.File]::Open("$statePath.lock", 'OpenOrCreate', 'ReadWrite', 'None')
try {
    $current = Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
    if ($current.slot -isnot [string] -or $current.slot -cne $selection.slot) {
        throw "GATEWAY_SLOT_CHANGED"
    }
    if ($RunningImageId) { Assert-RunningImage }
    $temporary = "$statePath.$([guid]::NewGuid()).tmp"
    @{ slot = $Target } | ConvertTo-Json -Compress | Set-Content -LiteralPath $temporary -NoNewline -Encoding ascii
    [IO.File]::Replace($temporary, $statePath, [System.Management.Automation.Language.NullString]::Value)
} finally {
    $lock.Dispose()
}

Write-Host "Promoted $Target. New wake-proxy requests use this slot; keep the previous slot running until drain metrics reach zero."
