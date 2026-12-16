#!/usr/bin/env bash
# Prepare only the explicitly reserved monitoring paths, never overwrite data.
set -euo pipefail
[[ "$(id -u)" == 0 && "$(hostname -s)" == srv2278915 ]]
base=/var/lib/platform-data/m6
if [[ -e "$base" ]]; then
  [[ -d "$base" && ! -L "$base" && "$(stat -c '%u:%g:%a' "$base")" == 0:0:755 ]]
else
  install -d -m 0755 -o 0 -g 0 "$base"
fi
for entry in prometheus:65534 loki:10001 grafana:472; do
  name=${entry%:*}
  uid=${entry#*:}
  path="$base/$name"
  if [[ -e "$path" || -L "$path" ]]; then
    [[ -d "$path" && ! -L "$path" && "$(stat -c '%u:%g:%a' "$path")" == "$uid:$uid:750" ]]
  else
    install -d -m 0750 -o "$uid" -g "$uid" "$path"
  fi
  printf 'PASS directory %s\n' "$name"
done
