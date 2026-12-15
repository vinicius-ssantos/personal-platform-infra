#!/usr/bin/env bash
set -euo pipefail
k() { k3s kubectl "$@"; }
d() { k -n data "$@"; }
pg() { d exec m5-client -c postgres -- sh -ec 'export PGPASSWORD="$APP_A_PASSWORD" PGCONNECT_TIMEOUT=5; exec psql -X -v ON_ERROR_STOP=1 -h platform-postgres -U m5_a -d m5_a -qAt "$@"' sh "$@"; }
pgb() { d exec m5-client -c postgres -- sh -ec 'export PGPASSWORD="$APP_B_PASSWORD" PGCONNECT_TIMEOUT=5; exec psql -X -v ON_ERROR_STOP=1 -h platform-postgres -U m5_b -d m5_b -qAt "$@"' sh "$@"; }
ra() { d exec m5-client -c redis -- sh -ec 'export REDISCLI_AUTH="$APP_A_PASSWORD"; exec redis-cli -e --raw -h platform-redis --user m5_a "$@"' sh "$@"; }
rb() { d exec m5-client -c redis -- sh -ec 'export REDISCLI_AUTH="$APP_B_PASSWORD"; exec redis-cli -e --raw -h platform-redis --user m5_b "$@"' sh "$@"; }
pass() { echo "PASS $*"; }
require_eq() { [[ "$1" == "$2" ]] || { echo "FAIL $3"; exit 1; }; pass "$3"; }
cleanup() { d delete pod m5-client --ignore-not-found --wait=true >/dev/null; k -n bff delete pod m5-denied --ignore-not-found --wait=true >/dev/null; }
trap cleanup EXIT
d wait --for=condition=Ready pod/m5-client --timeout=120s
require_eq "$(pg -c "SELECT count(*) FROM pg_extension WHERE extname='vector'")" 1 PGVECTOR_A
require_eq "$(pgb -c "SELECT count(*) FROM pg_extension WHERE extname='vector'")" 1 PGVECTOR_B
pg -c "CREATE TABLE IF NOT EXISTS m5_probe(id int PRIMARY KEY, embedding vector(3)); INSERT INTO m5_probe VALUES(1,'[1,2,3]') ON CONFLICT(id) DO UPDATE SET embedding=excluded.embedding;"
require_eq "$(pg -c "SELECT embedding <-> '[1,2,3]'::vector FROM m5_probe WHERE id=1")" 0 VECTOR_DISTANCE
pgb -c "CREATE TABLE IF NOT EXISTS m5_probe(id int PRIMARY KEY, payload text); INSERT INTO m5_probe VALUES(1,'m5-b-synthetic') ON CONFLICT(id) DO UPDATE SET payload=excluded.payload;"
require_eq "$(pgb -c "SELECT payload FROM m5_probe WHERE id=1")" m5-b-synthetic POSTGRES_B
if d exec m5-client -c postgres -- sh -ec 'PGPASSWORD="$APP_A_PASSWORD" PGCONNECT_TIMEOUT=3 psql -X -h platform-postgres -U m5_a -d m5_b -c "SELECT 1"' >/dev/null 2>&1; then echo FAIL A_CROSS_DB; exit 1; fi
pass A_CROSS_DB_DENIED
if d exec m5-client -c postgres -- sh -ec 'PGPASSWORD="$APP_B_PASSWORD" PGCONNECT_TIMEOUT=3 psql -X -h platform-postgres -U m5_b -d m5_a -c "SELECT 1"' >/dev/null 2>&1; then echo FAIL B_CROSS_DB; exit 1; fi
pass B_CROSS_DB_DENIED
if d exec m5-client -c postgres -- sh -ec 'PGPASSWORD=invalid-synthetic PGCONNECT_TIMEOUT=3 psql -X -h platform-postgres -U m5_a -d m5_a -c "SELECT 1"' >/dev/null 2>&1; then echo FAIL WRONG_PASSWORD; exit 1; fi
pass WRONG_PASSWORD_DENIED
require_eq "$(pg -c "SELECT (NOT rolsuper AND NOT rolcreaterole AND NOT rolcreatedb AND NOT rolreplication)::int FROM pg_roles WHERE rolname=current_user")" 1 POSTGRES_LEAST_PRIVILEGE
require_eq "$(ra set a:m5-probe m5-a-synthetic)" OK REDIS_A_WRITE
require_eq "$(rb set b:m5-probe m5-b-synthetic)" OK REDIS_B_WRITE
require_eq "$(ra get a:m5-probe)" m5-a-synthetic REDIS_A_READ
require_eq "$(rb get b:m5-probe)" m5-b-synthetic REDIS_B_READ
if ra get b:m5-probe >/dev/null 2>&1; then echo FAIL REDIS_A_CROSS_KEY; exit 1; fi
pass REDIS_A_CROSS_KEY_DENIED
if rb get a:m5-probe >/dev/null 2>&1; then echo FAIL REDIS_B_CROSS_KEY; exit 1; fi
pass REDIS_B_CROSS_KEY_DENIED
if ra flushall >/dev/null 2>&1; then echo FAIL REDIS_ADMIN; exit 1; fi
pass REDIS_ADMIN_DENIED
if d exec m5-client -c redis -- redis-cli -e -h platform-redis ping >/dev/null 2>&1; then echo FAIL REDIS_UNAUTHENTICATED; exit 1; fi
pass REDIS_UNAUTHENTICATED_DENIED
if k auth can-i get secrets -n data --as=system:serviceaccount:bff:platform-reader | grep -qx yes; then echo FAIL RBAC; exit 1; fi
pass RBAC_CROSS_NAMESPACE_DENIED
k -n bff wait --for=condition=Ready pod/m5-denied --timeout=90s
pg_ip="$(d get pod platform-postgres-0 -o jsonpath='{.status.podIP}')"
redis_ip="$(d get pod platform-redis-0 -o jsonpath='{.status.podIP}')"
for target in "$pg_ip:5432" "$redis_ip:6379"; do
  host="$(echo "$target" | cut -d: -f1)"; port="$(echo "$target" | cut -d: -f2)"
  if k -n bff exec m5-denied -- timeout 4 bash -c 'exec 3<>/dev/tcp/$1/$2' -- "$host" "$port" >/dev/null 2>&1; then echo FAIL NETWORK_DENY "$port"; exit 1; fi
  pass NETWORK_DENY_PORT_"$port"
done
pg_uid="$(d get pod platform-postgres-0 -o jsonpath='{.metadata.uid}')"
redis_uid="$(d get pod platform-redis-0 -o jsonpath='{.metadata.uid}')"
sleep 2
d delete pod platform-postgres-0 platform-redis-0 --wait=true --timeout=90s
d rollout status statefulset/platform-postgres --timeout=120s
d rollout status statefulset/platform-redis --timeout=120s
[[ "$pg_uid" != "$(d get pod platform-postgres-0 -o jsonpath='{.metadata.uid}')" ]] || exit 1
[[ "$redis_uid" != "$(d get pod platform-redis-0 -o jsonpath='{.metadata.uid}')" ]] || exit 1
pass BOTH_PODS_RECREATED
require_eq "$(pg -c "SELECT embedding <-> '[1,2,3]'::vector FROM m5_probe WHERE id=1")" 0 POSTGRES_A_PERSISTENCE
require_eq "$(pgb -c "SELECT payload FROM m5_probe WHERE id=1")" m5-b-synthetic POSTGRES_B_PERSISTENCE
require_eq "$(ra get a:m5-probe)" m5-a-synthetic REDIS_A_PERSISTENCE
require_eq "$(rb get b:m5-probe)" m5-b-synthetic REDIS_B_PERSISTENCE
d get pods,pvc,svc
k get resourcequota -A
echo M5_SYNTHETIC_TESTS_PASS
