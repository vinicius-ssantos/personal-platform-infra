param(
    [Parameter(Mandatory = $true)][string]$StatementPath,
    [Parameter(Mandatory = $true)][string]$SignaturePath,
    [Parameter(Mandatory = $true)][string]$CertificateThumbprint,
    [Parameter(Mandatory = $true)][ValidatePattern('^[0-9a-fA-F]{64}$')][string]$TrustedPublicKeySha256,
    [Parameter(Mandatory = $true)][ValidatePattern('^[0-9a-fA-F]{64}$')][string]$ConfirmStatementSha256
)

$ErrorActionPreference = 'Stop'
$thumbprint = $CertificateThumbprint -replace '\s', ''
$cert = Get-Item -LiteralPath "Cert:\CurrentUser\My\$thumbprint"
if (-not $cert.HasPrivateKey) { throw 'Signer certificate has no private key.' }

$public = [System.Security.Cryptography.X509Certificates.ECDsaCertificateExtensions]::GetECDsaPublicKey($cert)
if (-not $public -or $public.KeySize -ne 256) { throw 'Expected an ECDSA P-256 signer.' }
$spki = $public.ExportSubjectPublicKeyInfo()
$fingerprint = [Convert]::ToHexString(
    [System.Security.Cryptography.SHA256]::HashData($spki)
).ToLowerInvariant()
if ($fingerprint -ne $TrustedPublicKeySha256.ToLowerInvariant()) {
    throw 'Signer certificate does not match the pinned public key.'
}

$statement = [System.IO.File]::ReadAllBytes([System.IO.Path]::GetFullPath($StatementPath))
$statementHash = [Convert]::ToHexString(
    [System.Security.Cryptography.SHA256]::HashData($statement)
).ToLowerInvariant()
if ($statementHash -ne $ConfirmStatementSha256.ToLowerInvariant()) {
    throw 'Statement digest confirmation does not match.'
}

$signaturePathResolved = [System.IO.Path]::GetFullPath($SignaturePath)
if (Test-Path -LiteralPath $signaturePathResolved) {
    throw 'Refusing to overwrite an existing signature file.'
}
$private = [System.Security.Cryptography.X509Certificates.ECDsaCertificateExtensions]::GetECDsaPrivateKey($cert)
try {
    $signature = $private.SignData(
        $statement,
        [System.Security.Cryptography.HashAlgorithmName]::SHA256,
        [System.Security.Cryptography.DSASignatureFormat]::Rfc3279DerSequence
    )
} finally {
    $private.Dispose()
    $public.Dispose()
}
if ($signature.Length -lt 8 -or $signature.Length -gt 72) {
    throw 'Unexpected ECDSA signature size.'
}
[System.IO.File]::WriteAllBytes($signaturePathResolved, $signature)
"SIGNED_STATEMENT_SHA256=$statementHash"
