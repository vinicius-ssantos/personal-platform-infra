#!/usr/bin/env bash
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
out="${RUNNER_TEMP:-${TMPDIR:-/tmp}}/m8-egress-proxy"
image="localhost/m8-squid-ubuntu:7.7-0ubuntu0.26.04.2-ci"
scanner="aquasec/trivy@sha256:2549d88efbca87517ad102cbd43e741624b5ecd04cb86fa17798774f5a80844c"
grype="ghcr.io/anchore/grype@sha256:013e16ae96bd64108973e3e9fecec63f7ff276358d34c46c25d33e2aac96539f"
archive="$out/m8-egress-proxy.oci.tar"
metadata="$out/build-metadata.json"
docker_archive="$out/m8-egress-proxy.docker.tar"

mkdir -p "$out"
kubectl kustomize "$root/k8s/overlays/m8-wave1-egress-proxy" \
  | python3 "$root/scripts/verify-vps-m8-egress-proxy.py"
python3 -m unittest tests.test_vps_m8_egress_proxy -v

build=(docker buildx build --platform linux/amd64 --provenance=mode=max
  --sbom=generator=docker/buildkit-syft-scanner@sha256:a190379321cf51fba8c284a1834555b55e7bf58d577d574db23370461defc430
  --output "type=oci,dest=$archive" --metadata-file "$metadata" --tag "$image")
if [[ -n "${BUILDX_BUILDER:-}" ]]; then
  build+=(--builder "$BUILDX_BUILDER")
fi
build+=("$root/images/m8-egress-proxy")
"${build[@]}"

docker_build=(docker buildx build --platform linux/amd64 --provenance=false --sbom=false
  --output "type=docker,dest=$docker_archive" --tag "$image")
if [[ -n "${BUILDX_BUILDER:-}" ]]; then
  docker_build+=(--builder "$BUILDX_BUILDER")
fi
docker_build+=("$root/images/m8-egress-proxy")
"${docker_build[@]}"

expected_revision="${GITHUB_SHA:-}"
verify=(python3 "$root/scripts/verify-m8-egress-proxy-oci.py"
  --archive "$archive" --metadata "$metadata" --docker-archive "$docker_archive"
  --expected-docker-tag "$image" --json-out "$out/oci-verification.json")
if [[ -n "$expected_revision" ]]; then
  verify+=(--expected-revision "$expected_revision")
fi
"${verify[@]}"

docker load --input "$docker_archive"
mkdir -p "$out/trivy-cache" "$out/grype-db"
: > "$out/trivy.json"
docker run --rm \
  --mount "type=bind,source=$docker_archive,target=/image.tar,readonly" \
  --mount "type=bind,source=$out/trivy-cache,target=/root/.cache/trivy" \
  --mount "type=bind,source=$out/trivy.json,target=/trivy.json" \
  "$scanner" image --input /image.tar --scanners vuln \
  --format json --output /trivy.json --timeout 10m

docker run --rm \
  --mount "type=bind,source=$root,target=/repo,readonly" \
  --mount "type=bind,source=$archive,target=/image.oci.tar,readonly" \
  --mount "type=bind,source=$out/grype-db,target=/grype-db" --workdir /repo \
  --env GRYPE_DB_CACHE_DIR=/grype-db \
  "$grype" oci-archive:/image.oci.tar --output json \
  > "$out/grype-raw.json"
docker run --rm \
  --mount "type=bind,source=$root,target=/repo,readonly" \
  --mount "type=bind,source=$archive,target=/image.oci.tar,readonly" \
  --mount "type=bind,source=$out/grype-db,target=/grype-db" --workdir /repo \
  --env GRYPE_DB_CACHE_DIR=/grype-db \
  "$grype" oci-archive:/image.oci.tar \
  --vex /repo/security/m8-egress-proxy-cve-2026-150246.vex.json --output json \
  > "$out/grype-vex.json"
python3 "$root/scripts/verify-m8-egress-proxy-scans.py" \
  --trivy "$out/trivy.json" --grype-raw "$out/grype-raw.json" \
  --grype-vex "$out/grype-vex.json" \
  --vex-document "$root/security/m8-egress-proxy-cve-2026-150246.vex.json" \
  --json-out "$out/scan-verification.json"

container="m8-egress-proxy-acl-ci"
cleanup() { docker rm -f "$container" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker run --detach --rm --name "$container" \
  --read-only --cap-drop ALL --security-opt no-new-privileges \
  --memory 256m --cpus 0.5 --pids-limit 32 \
  --tmpfs /tmp:rw,noexec,nosuid,nodev,size=16m,uid=13,gid=13,mode=1777 \
  --publish 127.0.0.1:13128:3128 \
  --mount "type=bind,source=$root/k8s/overlays/m8-wave1-egress-proxy/squid.conf,target=/etc/squid/squid.conf,readonly" \
  "$image" -N -f /etc/squid/squid.conf >/dev/null
for _ in $(seq 1 20); do
  if python3 -c 'import socket; s=socket.create_connection(("127.0.0.1",13128),timeout=1); s.close()' 2>/dev/null; then
    break
  fi
  sleep 1
done
python3 "$root/scripts/test-m8-squid-acl-runtime.py" --proxy-host 127.0.0.1 --proxy-port 13128
cleanup
trap - EXIT

printf 'M8_EGRESS_PROXY_QUALIFICATION=PASS_LOCAL_IMAGE_AND_ACL\n'
