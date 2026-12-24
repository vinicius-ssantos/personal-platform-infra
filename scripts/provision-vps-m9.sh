#!/usr/bin/env bash
# Roda na VPS, depois de aplicar o namespace. Cria banco, role e Secrets do AO sem exibir valores.
# Uso: sudo bash provision-vps-m9.sh            (só confere)
#      sudo bash provision-vps-m9.sh --apply
set -euo pipefail
kubectl() { k3s kubectl "$@"; }
pg() { kubectl -n data exec -i platform-postgres-0 -- psql -X -U postgres -v ON_ERROR_STOP=1 -qAt "$@"; }
exists() { kubectl -n "$1" get secret "$2" >/dev/null 2>&1; }

kubectl get namespace engineering >/dev/null
role=$(pg -c "select count(*) from pg_roles where rolname='ao'")
db=$(pg -c "select count(*) from pg_database where datname='ao'")
for s in ao-db ao-grant ghcr-pull-secret; do
  if exists engineering "$s"; then echo "secret $s: existe"; else echo "secret $s: ausente"; fi
done
echo "role ao: $role; banco ao: $db"
[ "${1:-}" = "--apply" ] || { echo "nada alterado (use --apply)"; exit 0; }

umask 077
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
rand() { openssl rand -base64 32 | tr '+/' '-_' | tr -d '=\n'; }

if ! exists engineering ao-db; then
  rand >"$tmp/password"
  kubectl -n engineering create secret generic ao-db --from-file=password="$tmp/password" >/dev/null
fi
if ! exists engineering ao-grant; then
  rand >"$tmp/credential"
  kubectl -n engineering create secret generic ao-grant --from-file=credential="$tmp/credential" >/dev/null
fi
password=$(kubectl -n engineering get secret ao-db -o jsonpath='{.data.password}' | base64 -d)
# A senha segue por stdin, fora da linha de comando.
if [ "$role" = 0 ]; then verb=CREATE; else verb=ALTER; fi
printf "%s ROLE ao LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION CONNECTION LIMIT 6 PASSWORD '%s';\n" \
  "$verb" "$password" | pg >/dev/null
[ "$db" = 1 ] || pg -c "CREATE DATABASE ao OWNER ao" >/dev/null
pg -c "REVOKE CONNECT ON DATABASE ao FROM PUBLIC" -c "GRANT CONNECT ON DATABASE ao TO ao" >/dev/null

# Reaproveita a credencial de leitura do GHCR já usada no namespace mcp.
if ! exists engineering ghcr-pull-secret; then
  kubectl -n mcp get secret ghcr-pull-secret -o jsonpath='{.data.\.dockerconfigjson}' | base64 -d >"$tmp/dockerconfig.json"
  kubectl -n engineering create secret generic ghcr-pull-secret \
    --type=kubernetes.io/dockerconfigjson --from-file=.dockerconfigjson="$tmp/dockerconfig.json" >/dev/null
fi

echo "bancos que a role ao consegue conectar:"
pg -c "select datname from pg_database where not datistemplate and has_database_privilege('ao',datname,'CONNECT') order by 1"
