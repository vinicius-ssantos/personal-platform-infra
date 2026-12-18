#Requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateNotNullOrEmpty()]
    [string]$OutputTar,

    [string]$MetadataFile,

    [ValidateNotNullOrEmpty()]
    [string]$Builder = "desktop-linux"
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$context = Join-Path $root "images/m8-egress-proxy"
$image = "localhost/m8-squid-ubuntu:7.7-0ubuntu0.26.04.2"
$sbomGenerator = "docker/buildkit-syft-scanner@sha256:a190379321cf51fba8c284a1834555b55e7bf58d577d574db23370461defc430"

$outputFullPath = [System.IO.Path]::GetFullPath($OutputTar)
if ([string]::IsNullOrWhiteSpace($MetadataFile)) {
    $MetadataFile = "$outputFullPath.metadata.json"
}
$metadataFullPath = [System.IO.Path]::GetFullPath($MetadataFile)
foreach ($path in @($outputFullPath, $metadataFullPath)) {
    $parent = Split-Path -Parent $path
    if (-not (Test-Path -LiteralPath $parent)) {
        New-Item -ItemType Directory -Path $parent -Force | Out-Null
    }
}

$arguments = @(
    "buildx", "build",
    "--builder", $Builder,
    "--platform", "linux/amd64",
    "--provenance=mode=max",
    "--sbom=generator=$sbomGenerator",
    "--output", "type=oci,dest=$outputFullPath",
    "--metadata-file", $metadataFullPath,
    "--tag", $image,
    $context
)
& docker @arguments
if ($LASTEXITCODE -ne 0) {
    throw "docker buildx build failed with exit code $LASTEXITCODE"
}
Write-Output "OCI archive: $outputFullPath"
Write-Output "Build metadata: $metadataFullPath"
Write-Output "SBOM generator: $sbomGenerator"
Write-Output "The OCI output is local; this script does not push or deploy."
