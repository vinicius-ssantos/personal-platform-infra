#!/usr/bin/env bash
# Indexa um commit a partir de um git bundle e emite a credencial de leitura (30 dias). Roda na VPS.
# Uso: sudo bash scripts/ingest-vps-ke.sh <bundle> <dono/repo> <commit> <manifesto.json> <imagem@digest>
set -euo pipefail
[ $# = 5 ] || { sed -n 3p "$0"; exit 2; }
bundle=$1 repo=$2 commit=$3 manifest=$4 image=$5
kubectl() { k3s kubectl "$@"; }
k() { kubectl -n knowledge "$@"; }
ollama=docker.io/ollama/ollama@sha256:bfc9c6d53cc6989aa5131a6fde6b162b2802d4d337657f3253b5f69579bddeee
umask 077
tmp=$(mktemp -d)
cleanup() { k delete pod ke-ingest --ignore-not-found --wait=true >/dev/null; k scale deploy/ke-context --replicas=1 >/dev/null; rm -rf "$tmp"; }
trap cleanup EXIT
# A cota não comporta o serviço e a ingestão ao mesmo tempo.
k scale deploy/ke-context --replicas=0 >/dev/null
k wait --for=delete pod -l app=ke-context --timeout=120s >/dev/null
k delete pod ke-ingest --ignore-not-found --wait=true >/dev/null

k apply -f - >/dev/null <<POD
apiVersion: v1
kind: Pod
metadata:
  name: ke-ingest
  labels: {part-of: knowledge-engine}
spec:
  restartPolicy: Never
  activeDeadlineSeconds: 1800
  automountServiceAccountToken: false
  securityContext: {runAsNonRoot: true, runAsUser: 10001, runAsGroup: 10001, fsGroup: 10001, seccompProfile: {type: RuntimeDefault}}
  containers:
    - name: ollama
      image: $ollama
      env:
        - {name: OLLAMA_HOST, value: "127.0.0.1:11434"}
        - {name: OLLAMA_MODELS, value: /models}
        - {name: HOME, value: /tmp}
        - {name: OLLAMA_NOPRUNE, value: "1"}
      resources: {requests: {cpu: 100m, memory: 1Gi}, limits: {cpu: "3", memory: 2Gi}}
      securityContext: {allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities: {drop: [ALL]}}
      volumeMounts: [{name: models, mountPath: /models, readOnly: true}, {name: tmp, mountPath: /tmp}]
    - name: ke
      image: $image
      command: [bash, -c]
      args:
        - |
          set -e
          until [ -f /work/ready ]; do sleep 2; done
          git clone -q /work/repo.bundle /work/repo
          git -C /work/repo remote set-url origin https://github.com/$repo.git
          git -C /work/repo checkout -q $commit
          for i in \$(seq 30); do (exec 3<>/dev/tcp/127.0.0.1/11434) 2>/dev/null && break; sleep 2; done
          exec java -jar /app/ke.jar --spring.profiles.active=recuperacao-pgvector,ingestao-corpus \
            --ke.v1.repo-root=/work/repo --ke.v1.manifest-file=/work/manifest.json \
            --ke.v1.allowed-repository=$repo --ke.v1.allowed-commit=$commit
      env:
        - {name: SPRING_DATASOURCE_URL, value: "jdbc:postgresql://platform-postgres.data.svc.cluster.local:5432/ke"}
        - {name: SPRING_DATASOURCE_USERNAME, value: ke_writer}
        - {name: SPRING_DATASOURCE_PASSWORD, valueFrom: {secretKeyRef: {name: ke-db, key: writer}}}
      resources: {requests: {cpu: 100m, memory: 384Mi}, limits: {cpu: "1", memory: 768Mi}}
      securityContext: {allowPrivilegeEscalation: false, readOnlyRootFilesystem: true, capabilities: {drop: [ALL]}}
      volumeMounts: [{name: work, mountPath: /work}, {name: tmp, mountPath: /tmp}]
  volumes:
    - {name: models, persistentVolumeClaim: {claimName: ke-models, readOnly: true}}
    - {name: work, emptyDir: {sizeLimit: 512Mi}}
    - {name: tmp, emptyDir: {sizeLimit: 128Mi}}
POD
k wait pod/ke-ingest --for=jsonpath='{.status.containerStatuses[?(@.name=="ke")].state.running}' --timeout=600s >/dev/null
k exec -i ke-ingest -c ke -- sh -c 'cat >/work/repo.bundle' <"$bundle"
k exec -i ke-ingest -c ke -- sh -c 'cat >/work/manifest.json; touch /work/ready' <"$manifest"
for _ in $(seq 360); do
  code=$(k get pod ke-ingest -o jsonpath='{.status.containerStatuses[?(@.name=="ke")].state.terminated.exitCode}')
  [ -n "$code" ] && break; sleep 5
done
line=$(k logs ke-ingest -c ke | grep -o 'ke_v1_publicacao geracao=[0-9a-f]\{64\} chunks=[0-9]* nova=[a-z]*' | tail -1 || true)
[ "${code:-1}" = 0 ] && [ -n "$line" ] || { k logs ke-ingest -c ke --tail=20 >&2; exit 1; }
echo "$line"
generation=$(echo "$line" | sed 's/.*geracao=\([0-9a-f]*\).*/\1/')

openssl rand -base64 32 | tr '+/' '-_' | tr -d '=\n' >"$tmp/token"
expires=$(date -u -d '+30 days' +%Y-%m-%dT%H:%M:%SZ)
# Uma concessão e uma credencial por repositório; as dos demais são preservadas.
k get secret ke-grants ke-token --ignore-not-found -o json >"$tmp/atual.json"
python3 - "$tmp" "$repo" "$commit" "$generation" "$expires" <<'PY'
import base64,hashlib,json,sys
d,repo,commit,generation,expires=sys.argv[1:]
raw=open(d+"/atual.json").read().strip()
itens={x["metadata"]["name"]:x.get("data",{}) for x in (json.loads(raw).get("items",[]) if raw else [])}
dec=lambda v: base64.b64decode(v).decode()
grants=json.loads(dec(itens["ke-grants"]["grants.json"]))["grants"] if "ke-grants" in itens else []
tokens={n:dec(v) for n,v in itens.get("ke-token",{}).items()}
if "token" in tokens: tokens["engineering-knowledge-engine"]=tokens.pop("token")
token=open(d+"/token").read()
tokens[repo.split("/")[1]]=token
grants=[g for g in grants if g["repository"]!=repo]
grants.append({"tokenSha256":hashlib.sha256(token.encode()).hexdigest(),"identity":"operador","repository":repo,
               "commitSha":commit,"generation":generation,"expiresAt":expires,"revoked":False})
def secret(name,data):
    return {"apiVersion":"v1","kind":"Secret","metadata":{"name":name,"namespace":"knowledge"},"type":"Opaque",
            "data":{n:base64.b64encode(v.encode()).decode() for n,v in data.items()}}
json.dump({"apiVersion":"v1","kind":"List","items":[secret("ke-grants",{"grants.json":json.dumps({"grants":grants})}),
           secret("ke-token",tokens)]},open(d+"/novo.json","w"))
PY
# replace/create não grava o conteúdo em anotação, ao contrário do apply.
if [ -s "$tmp/atual.json" ]; then k replace -f "$tmp/novo.json" >/dev/null 2>&1 || k create -f "$tmp/novo.json" >/dev/null; else k create -f "$tmp/novo.json" >/dev/null; fi
k rollout restart deploy/ke-context >/dev/null 2>&1 || true
echo "geracao=$generation expira=$expires (credencial no Secret ke-token, chave ${repo#*/})"
