#!/usr/bin/env bash
# Install only on the explicitly selected, hardened, empty VPS.
set -euo pipefail
expected_host="${1:?expected hostname required}"
bundle="${2:?bundle directory required}"
version=v1.36.1+k3s1
sha=a443db3fe9820cd93617ae67e4386d87c1514c1e96ceb30f4c2791c39065653c
test "$(id -u)" = 0
test "$(hostname)" = "$expected_host"
test "$(uname -m)" = x86_64
test -f /opt/personal-platform/.vps-m2-owned
test "$(sshd -T | grep '^permitrootlogin ')" = 'permitrootlogin no'
test "$(sshd -T | grep '^passwordauthentication ')" = 'passwordauthentication no'
ufw status | grep -qx 'Status: active'
test "$(docker ps -aq | wc -l)" = 0
if test -e /usr/local/bin/k3s || test -e /etc/rancher/k3s || test -e /var/lib/rancher/k3s || test -e /etc/systemd/system/k3s.service; then
  echo 'Existing K3s installation; use explicit reconciliation, not this installer' >&2
  exit 1
fi
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
curl --fail --silent --show-error --location --retry 3 --connect-timeout 15 --max-time 240   "https://github.com/k3s-io/k3s/releases/download/${version}/k3s" -o "$tmp/k3s"
printf '%s  %s\n' "$sha" "$tmp/k3s" | sha256sum -c -
install -d -m 0700 /etc/rancher/k3s
install -m 0600 "$bundle/config.yaml" /etc/rancher/k3s/config.yaml
install -m 0755 "$tmp/k3s" /usr/local/bin/k3s
install -m 0644 "$bundle/k3s.service" /etc/systemd/system/k3s.service
systemd-analyze verify /etc/systemd/system/k3s.service
systemctl daemon-reload
systemctl enable k3s
systemctl start --no-block k3s
echo K3S_INSTALL_STARTED
