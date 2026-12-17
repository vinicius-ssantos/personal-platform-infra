param()

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$evidenceRoot = Join-Path $env:LOCALAPPDATA 'PlatformVpsOperations\m8-signing\evidence'
$signer = Join-Path $PSScriptRoot 'sign-vps-m8-release.ps1'
$verifier = Join-Path $PSScriptRoot 'verify-vps-m8-artifact-trust.py'
$python = Get-Command py.exe -ErrorAction Stop
$openssl = 'C:\Program Files\Git\usr\bin'
if ((Test-Path -LiteralPath (Join-Path $openssl 'openssl.exe')) -and
    $env:PATH -notlike "*$openssl*") {
    $env:PATH = "$openssl;$env:PATH"
}
if (-not (Get-Command openssl.exe -ErrorAction SilentlyContinue)) {
    throw 'OpenSSL not found; install Git for Windows or add openssl.exe to PATH.'
}

$thumbprint = '514a83a173cedc89eb88c05ee969e1f69f646590'
$fingerprint = '72b7fab0af2252c88f1719640e088014aa58a554e8c69df20d882a4671005f0e'
$items = @(
    @{ key='gateway'; repo='vinicius-ssantos/central-mcp-gateway'; source='bbb73af9be60e3ccb82953aae1de325fbe0a51d3'; workflow='.github/workflows/release.yml'; index='5fa796a78e5ddd06733718f3cdb883f5c685ca34a181686e776a575075e8d593'; manifest='a12ced5d74cdb9e5090d83dce06e850decdd3e61a79f3f8e4404d4e4112c607c'; statement='66ebd3204785c4e47e104b19ca7c877b2d11e655ef608875d8abd09aa95aadd8' },
    @{ key='github-unified-mcp'; repo='vinicius-ssantos/github-unified-mcp'; source='72dbc348c57efeaa56117cbd4f2dca5817c915e3'; workflow='.github/workflows/release.yml'; index='271adae742b45c126e0033dba6616b88873f0202ec8113b119cd615dcaf8fadc'; manifest='646a36ce3922de5ea10d97e26f9aee12076f160b39ebdde6aa4ef91661b6a3fb'; statement='e99fd1638bf48af76533e6ac42177f2e84d57357e25c9023e2490b456cc8b52e' },
    @{ key='repo-research-mcp'; repo='vinicius-ssantos/repo-research-mcp'; source='1747f54d3b455788af596c9a02f425af37f12c38'; workflow='.github/workflows/publish-ghcr.yml'; index='440e65b9885e3855dee1403f03fad9fcb0915ac9a19b27c247faf126540c5793'; manifest='1cd0841f1b67d38efa1fa61e7a4679d2e6fe035fca3bf88e79d05c61e14f22fc'; statement='777f144edb262fdd0c3e8cd2639641d360eaaa4c3c08215fbd9bd7a3644c9e18' }
)

foreach ($item in $items) {
    $dir = Join-Path $evidenceRoot $item.key
    $statementPath = Join-Path $dir 'statement.json'
    if (-not (Test-Path -LiteralPath $statementPath)) {
        throw "Missing prepared statement for $($item.key). Run prepare-vps-m8-release-statements.py first."
    }
    $actual = (Get-FileHash -Algorithm SHA256 -LiteralPath $statementPath).Hash.ToLowerInvariant()
    if ($actual -ne $item.statement) { throw "Statement hash changed for $($item.key); refusing to sign." }
    if (Test-Path -LiteralPath (Join-Path $dir 'statement.sig')) {
        throw "Signature already exists for $($item.key); refusing to overwrite it."
    }
}

Write-Host 'Review each statement.json and its SHA256 before continuing:'
foreach ($item in $items) {
    Write-Host ("{0}: {1}" -f $item.key, $item.statement)
}
$confirmation = Read-Host 'After review, type SIGN M8 RELEASES to sign all three statements'
if ($confirmation -cne 'SIGN M8 RELEASES') { throw 'Signing cancelled.' }

foreach ($item in $items) {
    $dir = Join-Path $evidenceRoot $item.key
    $statementPath = Join-Path $dir 'statement.json'
    $signaturePath = Join-Path $dir 'statement.sig'
    & $signer -StatementPath $statementPath -SignaturePath $signaturePath `
        -CertificateThumbprint $thumbprint -TrustedPublicKeySha256 $fingerprint `
        -ConfirmStatementSha256 $item.statement

    $verifyArgs = @(
        '-3.13', $verifier, '--signer-algorithm', 'ecdsa-p256',
        '--repository', $item.repo, '--source-sha', $item.source,
        '--index-sha', $item.index, '--workflow', $item.workflow,
        '--signer-sha256', $fingerprint, '--statement', $statementPath,
        '--signature', $signaturePath, '--public-key', (Join-Path $root 'security\m8-offline-signer.pem'),
        '--index', (Join-Path $dir 'index.json'), '--manifest', (Join-Path $dir 'manifest.json'),
        '--attestation', (Join-Path $dir 'attestation.json'), '--sbom', (Join-Path $dir 'sbom.json'),
        '--provenance', (Join-Path $dir 'provenance.json')
    )
    & $python.Source @verifyArgs
    if ($LASTEXITCODE -ne 0) { throw "Signature verification failed for $($item.key)." }
    Write-Host "M8_SIGNATURE=VERIFIED artifact=$($item.key)"
}
