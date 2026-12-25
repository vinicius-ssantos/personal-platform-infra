#!/usr/bin/env bash
# Roda na VPS, depois de aplicar o namespace. Cria banco, papéis, Secret e baixa o modelo, sem exibir valores.
# Uso: sudo bash scripts/provision-vps-ke.sh            (só confere)
#      sudo bash scripts/provision-vps-ke.sh --apply
set -euo pipefail
kubectl() { k3s kubectl "$@"; }
pg() { kubectl -n data exec -i platform-postgres-0 -- psql -X -U postgres -v ON_ERROR_STOP=1 -qAt "$@"; }
exists() { kubectl -n knowledge get secret "$1" >/dev/null 2>&1; }
here=$(cd "$(dirname "$0")/.." && pwd)
models=/var/lib/platform-data/ke/models
model=qwen3-embedding:0.6b
digest=ac6da0dfba84a81fdbfbaf330198c33cd77c4cdfc53e8bc50eb581914a15621d
image=docker.io/ollama/ollama@sha256:668c3d617fb5909328accbb74eb435e2fde5573a6b8227636c6d90fa0abf52b5
manifest="$models/manifests/registry.ollama.ai/library/qwen3-embedding/0.6b"

kubectl get namespace knowledge >/dev/null
db=$(pg -c "select count(*) from pg_database where datname='ke'")
if exists ke-db; then echo "secret ke-db: existe"; else echo "secret ke-db: ausente"; fi
if [ -f "$manifest" ]; then echo "modelo: presente"; else echo "modelo: ausente"; fi
echo "banco ke: $db"
[ "${1:-}" = "--apply" ] || { echo "nada alterado (use --apply)"; exit 0; }

umask 077
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
rand() { openssl rand -base64 32 | tr '+/' '-_' | tr -d '=\n'; }
if ! exists ke-db; then
  rand >"$tmp/writer"; rand >"$tmp/reader"
  kubectl -n knowledge create secret generic ke-db --from-file=writer="$tmp/writer" --from-file=reader="$tmp/reader" >/dev/null
fi
value() { kubectl -n knowledge get secret ke-db -o "jsonpath={.data.$1}" | base64 -d; }

[ "$db" = 1 ] || pg -c "CREATE DATABASE ke" >/dev/null
pg -d ke <"$here/k8s/bootstrap/vps-ke/schema-v1.sql" >/dev/null
for role in writer reader; do
  n=$(pg -c "select count(*) from pg_roles where rolname='ke_$role'")
  if [ "$n" = 0 ]; then verb=CREATE; else verb=ALTER; fi
  if [ "$role" = reader ]; then limit=8; else limit=3; fi
  # A senha segue por stdin, fora da linha de comando.
  printf "%s ROLE ke_%s LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION CONNECTION LIMIT %s PASSWORD '%s';\n" \
    "$verb" "$role" "$limit" "$(value "$role")" | pg >/dev/null
done
pg -d ke >/dev/null <<'SQL'
REVOKE CONNECT ON DATABASE ke FROM PUBLIC;
GRANT CONNECT ON DATABASE ke TO ke_writer, ke_reader;
REVOKE ALL ON ke_snapshot_v1, ke_chunk_v1 FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO ke_writer, ke_reader;
GRANT SELECT, INSERT ON ke_snapshot_v1, ke_chunk_v1 TO ke_writer;
GRANT USAGE, SELECT ON SEQUENCE ke_chunk_v1_id_seq TO ke_writer;
GRANT SELECT ON ke_snapshot_v1, ke_chunk_v1 TO ke_reader;
SQL

# Pesos baixados uma vez no host, fora do cluster.
mkdir -p "$models"
if [ ! -f "$manifest" ]; then
  docker run -d --name ke-model-pull -e OLLAMA_MODELS=/models -v "$models:/models" "$image" >/dev/null
  trap 'docker rm -f ke-model-pull >/dev/null 2>&1 || true; rm -rf "$tmp"' EXIT
  for _ in $(seq 30); do docker exec ke-model-pull ollama list >/dev/null 2>&1 && break; sleep 2; done
  docker exec ke-model-pull ollama pull "$model" >/dev/null 2>&1
  docker rm -f ke-model-pull >/dev/null
fi
[ "$(sha256sum "$manifest" | cut -d' ' -f1)" = "$digest" ] || { echo "digest do modelo diverge" >&2; exit 1; }
chmod -R a+rX /var/lib/platform-data/ke
echo "provisionado; modelo conferido"
