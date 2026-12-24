#!/usr/bin/env bash
# Ensaios C1 a C5 da VPS-M9. Roda na VPS como root; reinicia o PostgreSQL da plataforma uma vez.
# Troca o Secret ao-grant a cada ensaio (cada credencial aceita um único grant).
# Uso: sudo bash vps-m9-acceptance.sh <diretorio-de-evidencias> </dev/null
set -euo pipefail
out=${1:?diretorio de evidencias}
mkdir -p "$out"
run=$(date -u +%H%M%S)
fail=0
K() { k3s kubectl "$@"; }
E() { K -n engineering "$@"; }
AO() { E exec deploy/ao-coordinator -c coordinator -- java -jar /app/agent-orchestrator.jar "$@"; }
sql() { K -n data exec platform-postgres-0 -- psql -X -U postgres -d ao -v ON_ERROR_STOP=1 -qAt -c "$1"; }
field() { AO status "$1" | python3 -c "import json,sys; d=json.load(sys.stdin); print($2)"; }
state() { field "$1" 'd["state"]'; }
attempts() { field "$1" 'sum(t["attempts"] for t in d["tasks"])'; }
done_count() { field "$1" 'sum(t["state"]=="COMPLETED" for t in d["tasks"])'; }
budget() { sql "select reserved_units||'/'||spent_units from ao_budget where budget_id='$1'"; }
check() { if [ "$2" = "$3" ]; then echo "PASS $1 ($2)"; else echo "FAIL $1: obtido '$2', esperado '$3'"; fail=1; fi; }
wait_for() { local goal=$1 want=$2 i; for i in $(seq 60); do [ "$(state "$goal")" = "$want" ] && return 0; sleep 3; done; return 0; }
wait_running() { local goal=$1 i; for i in $(seq 30); do
  [ "$(field "$goal" 'any(t["state"]=="RUNNING" for t in d["tasks"])')" = True ] && return 0; sleep 1; done; return 0; }
worker() { # <atraso-ms>: credencial nova, ainda sem grant, em um pod novo
  umask 077; local f; f=$(mktemp)
  openssl rand -base64 32 | tr '+/' '-_' | tr -d '=\n' >"$f"
  E create secret generic ao-grant --from-file=credential="$f" --dry-run=client -o yaml | E apply -f - >/dev/null
  rm -f "$f"
  E set env deploy/ao-worker AO_STEP_DELAY_MS="$1" >/dev/null
  E rollout restart deploy/ao-worker >/dev/null
  E rollout status deploy/ao-worker --timeout=120s >/dev/null
  E wait --for=delete pod -l app=ao-worker --field-selector=status.phase!=Running --timeout=60s >/dev/null 2>&1 || true
  sleep 5
}
delegate() { E exec deploy/ao-worker -c worker -- java -jar /app/agent-orchestrator.jar delegate "$1" "$2" 2; }
close() { case "$(state "$1")" in COMPLETED|CANCELLED|FAILED) ;; *) AO cancel "$1"; wait_for "$1" CANCELLED;; esac; }
save() { AO export "$1" >"$out/$1.json"; }

echo "== C3 sem grant"
worker 0
g="g0-$run"; AO submit "$g" "b0-$run" 30 a; sleep 12
check "sem grant, zero claim" "$(attempts "$g")" 0
delegate "b0-$run" 1 >/dev/null; wait_for "$g" COMPLETED
check "com grant, conclui" "$(state "$g")" COMPLETED; save "$g"

echo "== C1 fila durável com reinício do PostgreSQL e do coordenador"
worker 8000; b="b1-$run"; g="c1-$run"; delegate "$b" 20 >/dev/null
AO submit "$g" "$b" 30 a b c:a d:b e:c+d; sleep 12
before=$(done_count "$g")
K -n data delete pod platform-postgres-0 >/dev/null
K -n data rollout status statefulset/platform-postgres --timeout=180s >/dev/null
E rollout restart deploy/ao-coordinator >/dev/null
E rollout status deploy/ao-coordinator --timeout=180s >/dev/null
echo "concluidas antes do reinicio: $before de 5"
wait_for "$g" COMPLETED
check "objetivo concluido" "$(state "$g")" COMPLETED
check "uma evidencia por tarefa" "$(sql "select count(*) from ao_evidence where goal_id='$g'")" 5
check "sem efeito duplicado nem reserva presa" "$(budget "$b")" 0/5; save "$g"

echo "== C2 worker morto no meio da tarefa"
worker 20000; b="b2-$run"; g="c2-$run"; delegate "$b" 5 >/dev/null
AO submit "$g" "$b" 30 a; wait_running "$g"; sleep 3
E delete pod -l app=ao-worker --grace-period=0 --force >/dev/null 2>&1
wait_for "$g" COMPLETED
check "retomado e concluido" "$(state "$g")" COMPLETED
check "segunda tentativa" "$(attempts "$g")" 2
check "uma unidade gasta" "$(budget "$b")" 0/1; save "$g"

echo "== C2 worker atrasado é rejeitado"
worker 45000; b="b3-$run"; g="c2f-$run"; delegate "$b" 5 >/dev/null
AO submit "$g" "$b" 30 a; wait_running "$g"
E exec deploy/ao-worker -c worker -- env AO_WORKER_ID=novo AO_STEP_DELAY_MS=0 AO_PORT=8090 \
  timeout 60 java -jar /app/agent-orchestrator.jar worker >"$out/worker-novo.log" 2>&1 || true
check "concluido pelo worker novo" "$(state "$g")" COMPLETED
check "worker antigo recebeu DENIED" "$(E exec deploy/ao-worker -c worker -- wget -qO- http://127.0.0.1:8080/metrics | grep -c 'outcome="DENIED"')" 1
check "uma unidade gasta" "$(budget "$b")" 0/1; save "$g"

echo "== C3 grant revogado e expirado"
worker 0; b="b4-$run"; g="c3r-$run"; grant=$(delegate "$b" 5 | tail -1); AO revoke "$grant"
AO submit "$g" "$b" 30 a; sleep 12
check "revogado, zero claim" "$(attempts "$g")" 0; save "$g"; close "$g"
worker 0; b="b5-$run"; g="c3e-$run"; grant=$(delegate "$b" 5 | tail -1)
sql "update ao_grant set expires=clock_timestamp()-interval '1 second' where grant_id='$grant'" >/dev/null
AO submit "$g" "$b" 30 a; sleep 12
check "expirado, zero claim" "$(attempts "$g")" 0; save "$g"; close "$g"

echo "== C3 orçamento, cancelamento e revogação durante a execução"
worker 0; b="b6-$run"; g="c3b-$run"; delegate "$b" 1 >/dev/null
AO submit "$g" "$b" 30 a b; sleep 20
check "uma conclusao com uma unidade" "$(done_count "$g")" 1
check "um unico claim" "$(attempts "$g")" 1
check "sem estouro" "$(budget "$b")" 0/1; save "$g"; close "$g"
worker 20000; b="b7-$run"; g="c3c-$run"; delegate "$b" 5 >/dev/null
AO submit "$g" "$b" 30 a; wait_running "$g"; sleep 3; AO cancel "$g"; sleep 30
check "cancelado" "$(state "$g")" CANCELLED
check "nada gasto nem reservado" "$(budget "$b")" 0/0; save "$g"
worker 20000; b="b8-$run"; g="c3v-$run"; grant=$(delegate "$b" 5 | tail -1)
AO submit "$g" "$b" 30 a; wait_running "$g"; sleep 3; AO revoke "$grant"; sleep 45
check "revogado em execucao, sem conclusao" "$(done_count "$g")" 0
check "nada gasto nem reservado" "$(budget "$b")" 0/0; save "$g"; close "$g"

echo "== C4 evidencias sem segredos"
leak=0
for s in ao-db:password ao-grant:credential; do
  v=$(E get secret "${s%:*}" -o jsonpath="{.data.${s#*:}}" | base64 -d)
  if grep -qF -- "$v" "$out"/*; then leak=1; fi
  if E logs deploy/ao-worker --all-containers | grep -qF -- "$v"; then leak=1; fi
done
check "segredos ausentes das evidencias e logs" "$leak" 0
E get pods -o jsonpath='{range .items[*]}{.metadata.name}{" "}{.status.containerStatuses[0].imageID}{"\n"}{end}' >"$out/imagens.txt"

echo "== C5 backup e restauração em destino isolado"
image=$(K -n data get statefulset platform-postgres -o jsonpath='{.spec.template.spec.containers[0].image}')
E apply -f - >/dev/null <<POD
apiVersion: v1
kind: Pod
metadata: {name: restore-drill, namespace: engineering, labels: {app: restore-drill}}
spec:
  automountServiceAccountToken: false
  restartPolicy: Never
  securityContext: {runAsNonRoot: true, runAsUser: 999, runAsGroup: 999, fsGroup: 999, seccompProfile: {type: RuntimeDefault}}
  containers:
    - name: postgres
      image: $image
      env:
        - {name: PGDATA, value: /var/lib/postgresql/data/pgdata}
        - {name: POSTGRES_HOST_AUTH_METHOD, value: trust}
      args: [postgres, -c, listen_addresses=]
      resources: {requests: {cpu: 50m, memory: 128Mi}, limits: {cpu: 300m, memory: 384Mi}}
      securityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
      volumeMounts: [{name: data, mountPath: /var/lib/postgresql/data}]
  volumes: [{name: data, emptyDir: {sizeLimit: 256Mi}}]
POD
E wait --for=condition=Ready pod/restore-drill --timeout=120s >/dev/null
sleep 10
dump=$(mktemp); trap 'rm -f "$dump"; E delete pod restore-drill --ignore-not-found >/dev/null' EXIT
K -n data exec platform-postgres-0 -- pg_dump -U postgres -d ao --format=custom --no-owner --no-privileges >"$dump"
E exec -i restore-drill -- pg_restore -U postgres -d postgres --no-owner --no-privileges --exit-on-error <"$dump"
q="select concat_ws('/',(select count(*) from ao_goal),(select count(*) from ao_task),(select count(*) from ao_journal),(select count(*) from ao_evidence),(select count(*) from ao_budget),(select md5(string_agg(digest,',' order by goal_id,task_id)) from ao_evidence))"
check "restauracao igual a origem" "$(E exec restore-drill -- psql -U postgres -d postgres -qAt -c "$q")" "$(sql "$q")"

worker 0
echo "== estado final: worker com credencial sem grant"
E get pods
if [ "$fail" = 0 ]; then echo "RESULTADO: PASS"; else echo "RESULTADO: FAIL"; fi
exit "$fail"
