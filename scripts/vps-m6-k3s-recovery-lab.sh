#!/usr/bin/env bash
# Disposable GitHub-hosted CI only. Never mounts host K3s or production data.
set -euo pipefail
umask 077
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_ENVIRONMENT:-}" == github-hosted && "${RUNNER_OS:-}" == Linux ]] || {
  echo 'REFUSED: requires a disposable GitHub-hosted Linux runner' >&2; exit 1;
}
image='rancher/k3s@sha256:08fdebd14db9ab7d5ea821d5bfa95d02341a6ef886842fcc8d9dfd0e9fa9e0cd'
id="m6-ci-$(openssl rand -hex 8)"
src="$id-src"; dst="$id-dst"; net="$id-net"
a="$id-a"; b="$id-b"
tmp="$(mktemp -d)"
cleanup() {
  rc=$?
  trap - EXIT
  docker rm -f -v "$dst" "$src" >/dev/null 2>&1 || true
  docker volume rm "$a" "$b" >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  for home in "$tmp/public" "$tmp/recovery"; do
    if [[ -d "$home" ]]; then
      gpgconf --homedir "$home" --kill all >/dev/null 2>&1 || true
    fi
  done
  rm -rf -- "$tmp"
  if docker ps -a --format '{{.Names}}' | grep -Fxq "$src" ||
     docker ps -a --format '{{.Names}}' | grep -Fxq "$dst" ||
     docker volume ls --format '{{.Name}}' | grep -Fxq "$a" ||
     docker volume ls --format '{{.Name}}' | grep -Fxq "$b" ||
     docker network ls --format '{{.Name}}' | grep -Fxq "$net"; then
    echo 'FAIL_LAB_CLEANUP' >&2; rc=1
  else
    echo 'PASS_LAB_CLEANUP'
  fi
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
ready() {
  local name="$1" state
  for ((i=0;i<60;i++)); do
    if [[ "$(docker exec "$name" kubectl get --raw=/readyz 2>/dev/null || true)" == ok ]]; then
      return 0
    fi
    state="$(docker inspect --format '{{.State.Status}}' "$name")"
    [[ "$state" == running ]] || { echo 'FAIL_K3S_CONTAINER_EXITED' >&2; return 1; }
    sleep 2
  done
  echo 'FAIL_K3S_READINESS_TIMEOUT' >&2
  return 1
}
boot() {
  local name="$1" vol="$2"
  docker run -d --name "$name" --hostname m6-recovery-lab --network "$net" \
    --privileged --memory 2g --cpus 1.5 \
    --volume "$vol:/var/lib/rancher/k3s" "$image" server \
    --disable-agent --disable=traefik --disable=servicelb --disable=local-storage \
    --disable=metrics-server --disable=coredns --disable-cloud-controller \
    --disable-network-policy --secrets-encryption >/dev/null
  ready "$name"
}
verify_ciphertext() {
  local name="$1" dir="$tmp/check-$1"
  mkdir -m 700 "$dir"
  # Copy only the stopped synthetic SQLite datastore (including WAL, if any).
  # Validate the actual stored bytes instead of relying on node status API,
  # which failed in the agentless lab. Never print row values or token.
  docker cp "$name:/var/lib/rancher/k3s/server/db/." "$dir/"
  python3 - "$dir/state.db" <<'PY'
import sqlite3
import sys
from pathlib import Path
with sqlite3.connect(Path(sys.argv[1]).resolve().as_uri() + "?mode=ro", uri=True) as db:
    if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
        raise SystemExit("FAIL_SQLITE_INTEGRITY")
    row = db.execute(
        "SELECT value FROM kine WHERE name LIKE ? AND deleted = 0 ORDER BY id DESC LIMIT 1",
        ("%/secrets/default/m6-marker-secret",),
    ).fetchone()
    if not row or not isinstance(row[0], bytes):
        raise SystemExit("FAIL_SYNTHETIC_SECRET_ROW_ABSENT")
    if not row[0].startswith((b"k8s:enc:aescbc:v1:", b"k8s:enc:secretbox:v1:")):
        raise SystemExit("FAIL_SYNTHETIC_SECRET_NOT_ENCRYPTED_AT_REST")
    if b"synthetic-only" in row[0]:
        raise SystemExit("FAIL_SYNTHETIC_PLAINTEXT_PRESENT")
print("PASS_SQLITE_SECRET_ENCRYPTION_AT_REST")
PY
  rm -rf -- "$dir"
}
mkdir -m 700 "$tmp/public" "$tmp/recovery"
gpg --homedir "$tmp/recovery" --batch --pinentry-mode loopback --passphrase '' \
  --quick-generate-key 'M6 disposable CI recovery fixture' ed25519 cert 1d >/dev/null 2>&1
fp="$(gpg --homedir "$tmp/recovery" --batch --with-colons --list-keys |
  awk -F: '$1=="fpr" && !found {print $10; found=1}')"
[[ "$fp" =~ ^[A-F0-9]{40}$ ]]
gpg --homedir "$tmp/recovery" --batch --pinentry-mode loopback --passphrase '' \
  --quick-add-key "$fp" cv25519 encr 1d >/dev/null 2>&1
gpg --homedir "$tmp/recovery" --batch --export "$fp" |
  gpg --homedir "$tmp/public" --batch --import >/dev/null 2>&1
docker pull "$image" >/dev/null
docker network create "$net" >/dev/null
docker volume create "$a" >/dev/null
docker volume create "$b" >/dev/null
boot "$src" "$a"
docker exec "$src" kubectl create configmap m6-marker --from-literal=proof=synthetic-restore-ok >/dev/null
docker exec "$src" kubectl create secret generic m6-marker-secret --from-literal=proof=synthetic-only >/dev/null
echo 'PASS_SOURCE_READY_AND_MARKERS_CREATED'
# Clean shutdown of synthetic source only. Read-only archive includes the
# SQLite directory and original server token required to decrypt bootstrap data.
docker stop -t 30 "$src" >/dev/null
verify_ciphertext "$src"
docker run --rm --network none --volume "$a:/source:ro" --entrypoint /bin/sh "$image" -ec \
  'test -s /source/server/db/state.db; test -s /source/server/token; tar -chf - -C /source/server db token' |
  gpg --homedir "$tmp/public" --batch --trust-model always --recipient "$fp" \
    --encrypt --output "$tmp/backup.gpg"
test -s "$tmp/backup.gpg"
# No plaintext archive on the host. Recovery uses a distinct volume and keyring.
gpg --homedir "$tmp/recovery" --batch --decrypt "$tmp/backup.gpg" 2>/dev/null |
  docker run --rm -i --network none --volume "$b:/target" --entrypoint /bin/sh "$image" -ec \
    'umask 077; mkdir -p /target/server; tar -xf - -C /target/server; chmod 600 /target/server/token; test -s /target/server/db/state.db; test -s /target/server/token'
echo 'PASS_ENCRYPTED_ARCHIVE_RESTORED_TO_NEW_VOLUME'
boot "$dst" "$b"
[[ "$(docker exec "$dst" kubectl get configmap m6-marker -o 'jsonpath={.data.proof}')" == synthetic-restore-ok ]]
[[ "$(docker exec "$dst" kubectl get secret m6-marker-secret -o 'jsonpath={.data.proof}')" == c3ludGhldGljLW9ubHk= ]]
docker stop -t 30 "$dst" >/dev/null
verify_ciphertext "$dst"
echo 'PASS_K3S_1361_RESTORE_FRESH_SERVER_CONFIGMAP_AND_ENCRYPTED_SECRET'
