#!/usr/bin/env python3
"""Synthetic M5 Redis AOF off-host backup and isolated M6 restore."""
import argparse
import base64
import hashlib
import io
import os
from pathlib import Path
import secrets
import subprocess
import tarfile
import time
import uuid

from importlib.machinery import SourceFileLoader
helper = SourceFileLoader("m6_pg_helper", str(Path(__file__).with_name("vps-m6-postgres-drill.py"))).load_module()
run, private_dir, exclusive_write = helper.run, helper.private_dir, helper.exclusive_write
IMAGE = "redis:7.4-alpine@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe"
REMOTE = """set -euo pipefail
k() { k3s kubectl -n data "$@"; }
[[ $(hostname -s) == srv2278915 ]]
[[ $(k get sts platform-redis -o jsonpath='{.spec.replicas}') == 1 ]]
[[ $(k get sts platform-redis -o jsonpath='{.status.readyReplicas}') == 1 ]]
[[ $(k get pods -o name | sort | tr '\\n' ' ') == 'pod/platform-postgres-0 pod/platform-redis-0 ' ]]
[[ -d /var/lib/platform-data/m5/redis/appendonlydir ]]
restore() {
    k scale sts/platform-redis --replicas=1 >&2
    k rollout status sts/platform-redis --timeout=90s >&2
}
trap restore EXIT
k scale sts/platform-redis --replicas=0 >&2
if k get pod platform-redis-0 >/dev/null 2>&1; then
    k wait --for=delete pod/platform-redis-0 --timeout=90s >&2
fi
[[ -z $(k get pod platform-redis-0 --ignore-not-found -o name) ]]
tar -C /var/lib/platform-data/m5/redis -cf - appendonlydir
"""

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ssh-key", required=True)
    a = p.parse_args()
    ssh = ["ssh.exe","-i",a.ssh_key,"-o","IdentitiesOnly=yes","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes","-o","ConnectTimeout=8","deploy@187.127.1.80"]
    # Only the synthetic M5 StatefulSet is temporarily stopped; no ACL files are exported.
    encoded = base64.b64encode(REMOTE.encode()).decode()
    dump = run(ssh + ["echo "+encoded+" | base64 -d | sudo -n bash"],timeout=220).stdout
    if len(dump) > 2_000_000:
        raise RuntimeError("unexpected synthetic archive size")
    with tarfile.open(fileobj=io.BytesIO(dump),mode="r:") as t:
        members=t.getmembers()
        if not members or any(not (m.isdir() or m.isfile()) or not m.name.startswith("appendonlydir") or ".." in Path(m.name).parts for m in members):
            raise RuntimeError("unexpected archive member")
        if not any(m.name.endswith(".manifest") for m in members):
            raise RuntimeError("missing AOF manifest")
    ready=run(ssh+["sudo -n k3s kubectl -n data rollout status sts/platform-redis --timeout=30s"])
    print("PASS CONSISTENT_SYNTHETIC_AOF_AND_SOURCE_READY",flush=True)
    home=private_dir(Path.home()/".local/state/platform-vps-m6-lab")
    archives=private_dir(home/"archives"); keys=private_dir(home/"keys"); gnupg=private_dir(home/"gnupg")
    token=uuid.uuid4().hex[:16]
    key=keys/f"{token}.redis.key"; archive=archives/f"{token}.redis.tar.gpg"
    exclusive_write(key,(secrets.token_urlsafe(48)+"\n").encode())
    gpg=["gpg","--homedir",str(gnupg),"--batch","--no-tty","--pinentry-mode","loopback","--passphrase-file",str(key)]
    encrypted=run(gpg+["--cipher-algo","AES256","--symmetric","--output","-"],dump).stdout
    exclusive_write(archive,encrypted)
    print("PASS ENCRYPTED_REDIS_OFF_HOST",flush=True)
    restored=run(gpg+["--decrypt"],archive.read_bytes()).stdout
    if hashlib.sha256(restored).digest()!=hashlib.sha256(dump).digest():
        raise RuntimeError("restore mismatch")
    if run(gpg+["--decrypt"],encrypted[:-30],check=False).returncode==0:
        raise RuntimeError("truncation accepted")
    print("PASS REDIS_INTEGRITY_AND_TRUNCATION",flush=True)
    name="platform-m6-redis-"+token
    created=False
    try:
        run(["docker.exe","run","-d","--name",name,"--network","none","--memory","256m","--cpus","0.25","--user","999:999","--label","platform.m6=synthetic-restore","--entrypoint","sh",IMAGE,"-c","sleep 300"],timeout=150)
        created=True
        run(["docker.exe","exec","-i",name,"sh","-ec","mkdir -p /tmp/m6-restore && cd /tmp/m6-restore && tar -xf -"],restored)
        # New local-only fixture credentials: do not copy production or source ACL secrets.
        passwords={x:secrets.token_urlsafe(32) for x in ("a","b")}
        acl="user default off\n"+"\n".join("user m5_"+x+" on #"+hashlib.sha256(passwords[x].encode()).hexdigest()+" ~"+x+":* -@all +ping +get" for x in ("a","b"))+"\n"
        run(["docker.exe","exec","-i",name,"sh","-ec","umask 077; cat > /tmp/m6-restore/users.acl"],acl.encode())
        run(["docker.exe","exec","-d",name,"redis-server","--bind","127.0.0.1","--dir","/tmp/m6-restore","--aclfile","/tmp/m6-restore/users.acl","--appendonly","yes","--maxmemory","64mb"])
        def client(who,keyname):
            return run(["docker.exe","exec","-i",name,"sh","-ec",'IFS= read -r REDISCLI_AUTH; export REDISCLI_AUTH; exec redis-cli -e --raw --user "$1" get "$2"',"sh","m5_"+who,keyname],(passwords[who]+"\n").encode(),check=False)
        for _ in range(30):
            r=client("a","a:m5-probe")
            if r.returncode==0 and r.stdout.strip()==b"m5-a-synthetic": break
            time.sleep(1)
        else: raise RuntimeError("restore A failed")
        if client("b","b:m5-probe").stdout.strip()!=b"m5-b-synthetic": raise RuntimeError("restore B failed")
        print("PASS REDIS_BOTH_KEYS_RESTORED",flush=True)
        if client("a","b:m5-probe").returncode==0 or client("b","a:m5-probe").returncode==0: raise RuntimeError("cross-key ACL bypass")
        print("PASS REDIS_RESTORE_ACL_ISOLATION",flush=True)
    finally:
        if created:
            run(["docker.exe","rm","-f","-v",name])
            print("PASS REDIS_FIXTURE_REMOVED",flush=True)
    print("M6_REDIS_LAB_PASS archive_bytes="+str(len(encrypted)),flush=True)

if __name__=="__main__":
    main()
