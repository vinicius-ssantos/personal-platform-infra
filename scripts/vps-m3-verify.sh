#!/usr/bin/env bash
set -euo pipefail
expected_host="${1:?expected hostname required}"
fixture="${2:?fixture YAML required}"
test "$(hostname)" = "$expected_host"
test "$(id -u)" = 0
k() { /usr/local/bin/k3s kubectl "$@"; }
k wait --for=condition=Ready nodes --all --timeout=120s
k get --raw=/readyz; echo
k -n kube-system rollout status deployment/coredns --timeout=120s
k -n kube-system rollout status deployment/metrics-server --timeout=120s
# Only clean up our named synthetic objects, and refuse pre-existing ones.
for pair in mcp/pod/m3-http-probe bff/pod/m3-allow-probe vos/pod/m3-deny-probe mcp/service/m3-http-probe mcp/secret/m3-encryption-probe; do
  IFS=/ read -r ns kind name <<<"$pair"
  test -z "$(k -n "$ns" get "$kind" "$name" --ignore-not-found -o name)"
done
cleanup() {
  k -n mcp delete pod m3-http-probe --ignore-not-found --wait=true --timeout=60s
  k -n bff delete pod m3-allow-probe --ignore-not-found --wait=true --timeout=60s
  k -n vos delete pod m3-deny-probe --ignore-not-found --wait=true --timeout=60s
  k -n mcp delete service m3-http-probe --ignore-not-found
  k -n mcp delete secret m3-encryption-probe --ignore-not-found
}
trap cleanup EXIT
k apply -f "$fixture"
for pair in mcp/m3-http-probe bff/m3-allow-probe vos/m3-deny-probe; do
  IFS=/ read -r ns name <<<"$pair"
  k -n "$ns" wait --for=condition=Ready "pod/$name" --timeout=180s
done
# Exercise actual pod traffic; DNS positive on both clients, service positive/negative.
url=http://m3-http-probe.mcp.svc.cluster.local:8080/
for ns in bff vos; do
  k -n "$ns" exec "m3-$([ "$ns" = bff ] && echo allow || echo deny)-probe" -- nslookup m3-http-probe.mcp.svc.cluster.local >/dev/null
done
for i in 1 2 3; do
  test "$(k -n bff exec m3-allow-probe -- wget -T 5 -qO- "$url")" = m3-network-ok
  if k -n vos exec m3-deny-probe -- wget -T 3 -qO- "$url" >/dev/null 2>&1; then
    echo 'Network policy negative test failed' >&2; exit 1
  fi
done
echo NETWORK_POSITIVE_NEGATIVE_OK
# RBAC scoped read, no cross-namespace access, no secrets/mutation.
for ns in mcp bff vos monitoring; do
  sa="system:serviceaccount:$ns:platform-reader"
  test "$(k auth can-i get pods -n "$ns" --as="$sa")" = yes
  test "$(k auth can-i get secrets -n "$ns" --as="$sa")" = no
  test "$(k auth can-i create pods -n "$ns" --as="$sa")" = no
  test "$(k auth can-i get nodes --as="$sa")" = no
  test "$(k -n "$ns" get serviceaccount default -o jsonpath='{.automountServiceAccountToken}')" = false
done
test "$(k auth can-i get pods -n vos --as=system:serviceaccount:mcp:platform-reader)" = no
echo RBAC_OK
test "$(k -n mcp get pod m3-http-probe -o jsonpath='{.spec.containers[0].resources.limits.cpu}')" = 100m
test "$(k -n mcp get pod m3-http-probe -o jsonpath='{.spec.containers[0].resources.requests.memory}')" = 64Mi
echo LIMIT_DEFAULTS_OK
# Server-side admission: quota and privileged pod must be rejected.
if output=$(cat <<'YAML' | k create --dry-run=server -f - 2>&1
apiVersion: v1
kind: Pod
metadata:
  name: m3-quota-negative
  namespace: mcp
spec:
  containers:
    - name: test
      image: busybox:1.37.0
      resources:
        requests:
          cpu: "2"
          memory: 64Mi
        limits:
          cpu: "2"
          memory: 128Mi
YAML
); then echo 'Quota negative test failed' >&2; exit 1; fi
grep -qi 'exceeded quota' <<<"$output"
if output=$(cat <<'YAML' | k create --dry-run=server -f - 2>&1
apiVersion: v1
kind: Pod
metadata:
  name: m3-psa-negative
  namespace: mcp
spec:
  hostNetwork: true
  containers:
    - name: test
      image: busybox:1.37.0
      securityContext:
        privileged: true
YAML
); then echo 'PSA negative test failed' >&2; exit 1; fi
grep -qi 'violates PodSecurity' <<<"$output"
if output=$(k -n mcp create service nodeport m3-nodeport-negative --tcp=80:8080 --dry-run=server 2>&1); then
  echo 'NodePort negative test failed' >&2; exit 1
fi
grep -qi 'exceeded quota' <<<"$output"
echo ADMISSION_NEGATIVES_OK
# Synthetic secret only; inspect storage prefix without dumping any datastore value.
k -n mcp create secret generic m3-encryption-probe --from-literal=probe=m3-synthetic-not-secret
test "$(k -n mcp get secret m3-encryption-probe -o jsonpath='{.data.probe}' | base64 -d)" = m3-synthetic-not-secret
python3 - <<'PY'
import sqlite3
db=sqlite3.connect("file:/var/lib/rancher/k3s/server/db/state.db?mode=ro",uri=True)
row=db.execute("SELECT value FROM kine WHERE name=? AND deleted=0 ORDER BY id DESC LIMIT 1",("/registry/secrets/mcp/m3-encryption-probe",)).fetchone()
assert row is not None, "Synthetic secret not found"
v=bytes(row[0])
assert b"k8s:enc:" in v and b"m3-synthetic-not-secret" not in v, "Encryption not proven"
print("SYNTHETIC_SECRET_ENCRYPTED_AT_REST")
PY
/usr/local/bin/k3s secrets-encrypt status
cleanup
trap - EXIT
k get pods -A
echo M3_TESTS_PASSED
