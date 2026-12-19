[CmdletBinding()]
param(
    [string] $Distribution = 'Ubuntu'
)

$ErrorActionPreference = 'Stop'
$restoreScript = '/mnt/c/Users/vinicius/Documents/workspace/personal-platform-infra-m8-execution-20261217/scripts/vps-m8-restore-rdb-local.py'
$vaultFile = '/mnt/c/Users/vinicius/AppData/Local/VPS-M6/recovery/.env'
$ciphertext = '/mnt/c/Users/vinicius/AppData/Local/Temp/m8-recovery-restore-20261219/capture.rdb.gpg'

& wsl.exe -d $Distribution --exec python3 $restoreScript --ciphertext $ciphertext --env-file $vaultFile
if ($LASTEXITCODE -ne 0) {
    throw "Restore isolado falhou (exit code $LASTEXITCODE). Envie somente a mensagem de erro; nunca compartilhe o .env ou a chave."
}
