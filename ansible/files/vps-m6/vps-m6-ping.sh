#!/bin/sh
# Avisa o monitor externo (batimento). Uso: vps-m6-ping.sh [fail]
# A URL é quase um segredo: fica em arquivo root 0600 e nunca vai para argumentos ou log.
set -eu
file=${VPS_M6_PING_FILE:-/etc/vps-m6/healthcheck.url}
[ -r "$file" ] || exit 0
url=$(tr -dc 'A-Za-z0-9:/._-' <"$file")
case $url in https://*) ;; *) echo "vps-m6-ping: URL ausente ou sem https" >&2; exit 1 ;; esac
[ "${1:-}" = fail ] && url=$url/fail
printf 'url = "%s"\n' "$url" | curl -fsS --max-time 10 --retry 2 -o /dev/null -K - 2>/dev/null ||
  { echo "vps-m6-ping: aviso ao monitor falhou" >&2; exit 1; }
