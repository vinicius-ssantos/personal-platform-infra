#!/usr/bin/env bash
set -euo pipefail
[[ $(id -u) = 0 ]] || { echo 'run as root'; exit 1; }
[[ $(hostname -s) = srv2278915 ]] || { echo 'unexpected host'; exit 1; }
for dir in /var/lib/platform-data/m5 /var/lib/platform-data/m5/postgres /var/lib/platform-data/m5/redis; do
  [[ ! -L "$dir" ]] || { echo 'symlink rejected'; exit 1; }
done
install -d -m 0750 -o root -g root /var/lib/platform-data/m5
install -d -m 0700 -o 999 -g 999 /var/lib/platform-data/m5/postgres /var/lib/platform-data/m5/redis
python3 - <<'PY'
import hashlib, json, secrets, subprocess
names = ['m5-postgres-admin','m5-postgres-a','m5-postgres-b','m5-redis-a','m5-redis-b','m5-redis-acl']
k = ['k3s','kubectl','-n','data']
existing = [bool(subprocess.check_output(k+['get','secret',n,'--ignore-not-found','-o','name']).strip()) for n in names]
if all(existing):
    print('secrets already provisioned; not rotated')
    raise SystemExit(0)
if any(existing):
    raise SystemExit('partial secret set; abort without rotation')
values = {n: secrets.token_urlsafe(48) for n in names[:-1]}
def hash_for(n): return hashlib.sha256(values[n].encode()).hexdigest()
acl = 'user default off\n' + '\n'.join('user m5_'+x+' on #'+hash_for('m5-redis-'+x)+' ~'+x+':* -@all +ping +get +set +del +exists +expire +ttl' for x in ('a','b')) + '\n'
items = [{'apiVersion':'v1','kind':'Secret','metadata':{'name':n,'namespace':'data'},'type':'Opaque','stringData':{'password':v}} for n,v in values.items()]
items.append({'apiVersion':'v1','kind':'Secret','metadata':{'name':names[-1],'namespace':'data'},'type':'Opaque','stringData':{'users.acl':acl}})
subprocess.run(k+['create','-f','-'],input=json.dumps({'apiVersion':'v1','kind':'List','items':items}).encode(),check=True)
PY
