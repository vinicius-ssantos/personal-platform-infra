param(
  [Parameter(Mandatory)]
  [ValidateSet('not-verified', 'central-mcp-gateway-v0.46.3-ready')]
  [string]$Readback,

  [Parameter(Mandatory)]
  [string]$ReadbackUtc,

  [int]$MaxAgeMinutes = 15
)

$ErrorActionPreference = 'Stop'
if ($MaxAgeMinutes -lt 1 -or $MaxAgeMinutes -gt 15) {
  throw 'FAIL_CLOSED: maximum readback age must be between 1 and 15 minutes.'
}
if ($Readback -cne 'central-mcp-gateway-v0.46.3-ready') {
  throw 'FAIL_CLOSED: a successful legacy OAuth readback is required; no Cloudflare credential was accessed.'
}

$readbackAt = [DateTimeOffset]::MinValue
$parsed = [DateTimeOffset]::TryParseExact(
  $ReadbackUtc,
  "yyyy-MM-dd'T'HH:mm:ss'Z'",
  [Globalization.CultureInfo]::InvariantCulture,
  [Globalization.DateTimeStyles]::AssumeUniversal,
  [ref]$readbackAt
)
if (-not $parsed) {
  throw 'FAIL_CLOSED: readback timestamp must use YYYY-MM-DDTHH:MM:SSZ.'
}

$age = [DateTimeOffset]::UtcNow - $readbackAt.ToUniversalTime()
if ($age -lt [TimeSpan]::Zero -or $age -gt [TimeSpan]::FromMinutes($MaxAgeMinutes)) {
  throw 'FAIL_CLOSED: legacy OAuth readback is not within the freshness window.'
}

Write-Output "Accepted operator readback attestation for central-mcp-gateway v0.46.3; age_seconds=$([int]$age.TotalSeconds)"
