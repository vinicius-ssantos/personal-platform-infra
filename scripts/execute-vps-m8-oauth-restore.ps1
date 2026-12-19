[CmdletBinding()]
param(
    [string] $Distribution = 'Ubuntu'
)

$ErrorActionPreference = 'Stop'

$bashScript = @'
set -euo pipefail
vault=/mnt/c/Users/vinicius/AppData/Local/VPS-M6/recovery
repo=/mnt/c/Users/vinicius/Documents/workspace/personal-platform-infra-m8-execution-20261217
ciphertext=/mnt/c/Users/vinicius/AppData/Local/Temp/m8-recovery-restore-20261219/capture.rdb.gpg
test -f "$vault/.env"
test -f "$repo/scripts/vps-m8-restore-rdb-local.py"
test -f "$ciphertext"
work="$(mktemp -d /dev/shm/vps-m6-recovery.XXXXXX)"
case "$work" in /dev/shm/vps-m6-recovery.*) ;; *) exit 1 ;; esac
chmod 700 "$work"
cleanup() {
  gpgconf --homedir "$work/gnupg" --kill gpg-agent >/dev/null 2>&1 || true
  case "$work" in /dev/shm/vps-m6-recovery.*) rm -rf -- "$work" ;; esac
}
trap cleanup EXIT
mkdir -m 700 "$work/gnupg"
python3 - "$vault/.env" "$work/private.asc" <<'PY'
import base64, pathlib, sys
source = pathlib.Path(sys.argv[1]).read_text(encoding="utf-8")
name = "VPS_M6_GPG_RECOVERY_PRIVATE_KEY_B64="
line = next(row for row in source.splitlines() if row.startswith(name))
pathlib.Path(sys.argv[2]).write_bytes(base64.b64decode(line[len(name):], validate=True))
PY
GNUPGHOME="$work/gnupg" gpg --batch --import "$work/private.asc" >/dev/null 2>&1
rm -f -- "$work/private.asc"
fingerprint="$(GNUPGHOME="$work/gnupg" gpg --batch --with-colons --list-secret-keys | awk -F: '$1=="fpr" {print $10; exit}')"
test "$fingerprint" = 8B7504783D49E6F8B8779A2A35B469F7EAE3226D
printf 'Recovery key available: %s\n' "$fingerprint"
GNUPGHOME="$work/gnupg" python3 "$repo/scripts/vps-m8-restore-rdb-local.py" --ciphertext "$ciphertext" --gnupg-home "$work/gnupg"
'@

$bashScript | & wsl.exe -d $Distribution --exec bash -s
if ($LASTEXITCODE -ne 0) {
    throw "Restore isolado falhou (exit code $LASTEXITCODE). Envie somente a mensagem de erro; nunca compartilhe o .env ou a chave."
}
