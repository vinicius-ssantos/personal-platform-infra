#Requires -Version 7.0
[CmdletBinding()]
param(
    [switch]$Apply,
    [string]$CredentialEnvFile = (Join-Path $env:LOCALAPPDATA 'PlatformVpsOperations\m8-gateway-oauth-20261218\.env'),
    # Repositórios que o Repo Research pode ler. O GitHub MCP tem a própria lista, no ConfigMap.
    [string[]]$Repository = @(
        'vinicius-ssantos/personal-platform-infra',
        'vinicius-ssantos/platform-vps-operations',
        'vinicius-ssantos/agent-orchestrator',
        'vinicius-ssantos/central-mcp-gateway',
        'vinicius-ssantos/github-unified-mcp',
        'vinicius-ssantos/repo-research-mcp',
        'vinicius-ssantos/engineering-knowledge-engine')
)

$ErrorActionPreference = 'Stop'

function Get-EnvValue([string]$Path, [string]$Name) {
    $found = $null
    foreach ($line in [System.IO.File]::ReadLines($Path)) {
        if ($line -match '^\s*(?:export\s+)?([^#=\s]+)\s*=\s*(.*)\s*$') {
            if ($Matches[1] -ceq $Name) {
                if ($null -ne $found) { throw "Duplicate variable $Name in credential file." }
                $value = $Matches[2].Trim()
                if ($value.Length -ge 2 -and
                    (($value[0] -eq '"' -and $value[-1] -eq '"') -or
                     ($value[0] -eq "'" -and $value[-1] -eq "'"))) {
                    $value = $value.Substring(1, $value.Length - 2)
                }
                $found = $value
            }
        }
    }
    if ([string]::IsNullOrWhiteSpace($found)) { throw "Required variable $Name is missing or empty." }
    return $found
}

function New-RandomHex {
    $bytes = [byte[]]::new(32)
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    try { return [Convert]::ToHexString($bytes).ToLowerInvariant() }
    finally { [Array]::Clear($bytes, 0, $bytes.Length) }
}

function To-SecretData([string]$Value) {
    return [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($Value))
}

if (-not (Test-Path -LiteralPath $CredentialEnvFile -PathType Leaf)) {
    throw 'Credential file not found; no Kubernetes request was sent.'
}
foreach ($name in $Repository) {
    if ($name -cnotmatch '^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$') { throw 'Repository must be owner/name.' }
}

# Keep GitHub metadata access and repository-content access in separate PATs.
$metadataToken = Get-EnvValue -Path $CredentialEnvFile -Name 'TOKEN_METADATA'
$contentToken = Get-EnvValue -Path $CredentialEnvFile -Name 'TOKEN_CONTENT'
$githubBearer = New-RandomHex
$researchKey = New-RandomHex
$data = @(
    @{
        apiVersion = 'v1'; kind = 'Secret'
        metadata = @{ name = 'm8-runtime-github-canary'; namespace = 'mcp' }
        type = 'Opaque'
        data = @{
            MCP_BEARER_TOKEN = To-SecretData $githubBearer
            GITHUB_TOKEN = To-SecretData $metadataToken
        }
    },
    @{
        apiVersion = 'v1'; kind = 'Secret'
        metadata = @{ name = 'm8-runtime-research-canary'; namespace = 'mcp' }
        type = 'Opaque'
        data = @{
            REPO_RESEARCH_SIDECAR_API_KEY = To-SecretData $researchKey
            REPO_RESEARCH_ALLOWED_REPOSITORIES = To-SecretData (ConvertTo-Json -InputObject @($Repository) -Compress)
            REPO_RESEARCH_GITHUB_TOKEN = To-SecretData $contentToken
        }
    },
    @{
        apiVersion = 'v1'; kind = 'Secret'
        metadata = @{ name = 'm8-gateway-upstream-auth'; namespace = 'mcp' }
        type = 'Opaque'
        data = @{
            GATEWAY_MCP_BEARER_TOKEN = To-SecretData $githubBearer
            GATEWAY_GITHUB_TOKEN = To-SecretData $metadataToken
            GATEWAY_REPO_RESEARCH_API_KEY = To-SecretData $researchKey
        }
    }
)

$manifest = ConvertTo-Json -InputObject @{ apiVersion = 'v1'; kind = 'List'; items = $data } -Depth 8 -Compress
$ssh = Get-Command ssh.exe -ErrorAction Stop
$identity = Join-Path $env:USERPROFILE '.ssh\hostinger_platform_deploy'
if (-not (Test-Path -LiteralPath $identity -PathType Leaf)) {
    throw 'Expected VPS SSH identity is missing; no Kubernetes request was sent.'
}

$remote = 'sudo -n /usr/local/bin/k3s kubectl apply --server-side --field-manager=m8-upstream-provisioner'
if (-not $Apply) { $remote += ' --dry-run=server' }
$remote += ' -f -'

$sshArgs = @(
    '-i', $identity,
    '-o', 'IdentitiesOnly=yes',
    '-o', 'BatchMode=yes',
    '-o', 'HostKeyAlias=187.127.1.80',
    '-o', 'StrictHostKeyChecking=yes',
    'deploy@100.70.103.115',
    $remote
)

$manifest | & $ssh.Source @sshArgs *> $null
$exitCode = $LASTEXITCODE
$manifest = $null
$metadataToken = $null
$contentToken = $null
$githubBearer = $null
$researchKey = $null
$data = $null

if ($exitCode -ne 0) {
    throw "Secret validation/application failed (exit $exitCode); SSH/kubectl output suppressed."
}

if ($Apply) {
    Write-Output 'M8 upstream Secrets applied; values suppressed.'
} else {
    Write-Output 'M8 upstream Secret server-side dry-run passed; no objects persisted.'
}
