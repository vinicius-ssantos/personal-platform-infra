#!/usr/bin/env python3
"""M6 synthetic-only off-host PostgreSQL restore drill. Run under WSL.
No production database, network publication, or cloud destination is touched.
"""
import argparse
import hashlib
import os
from pathlib import Path
import secrets
import subprocess
import time
import uuid

IMAGE = "pgvector/pgvector:pg17@sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061"

def run(args, data=None, timeout=90, check=True):
    p = subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout)
    if check and p.returncode:
        raise RuntimeError(f"{args[0]} failed with code {p.returncode}")
    return p

def private_dir(path):
    if path.is_symlink():
        raise RuntimeError("symlink refused")
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)
    if path.stat().st_uid != os.getuid():
        raise RuntimeError("unexpected owner")
    return path

def exclusive_write(path, data):
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(data)

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--ssh-key", required=True, help="Windows path to authorized deployment key")
    p.add_argument("--target", default="deploy@187.127.1.80", choices=["deploy@187.127.1.80"])
    a = p.parse_args()
    home = private_dir(Path.home() / ".local/state/platform-vps-m6-lab")
    archives = private_dir(home / "archives")
    keys = private_dir(home / "keys")
    gnupg = private_dir(home / "gnupg")
    token = uuid.uuid4().hex[:16]
    key = keys / f"{token}.key"
    archive = archives / f"{token}.pgdump.gpg"
    exclusive_write(key, (secrets.token_urlsafe(48) + "\n").encode())
    ssh = ["ssh.exe","-i",a.ssh_key,"-o","IdentitiesOnly=yes","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes","-o","ConnectTimeout=8",a.target]
    dump = run(ssh + ["sudo -n k3s kubectl -n data exec platform-postgres-0 -- pg_dump -U postgres -d m5_a --table=public.m5_probe --no-owner --no-privileges --format=custom"]).stdout
    if not dump.startswith(b"PGDMP") or len(dump) > 2_000_000:
        raise RuntimeError("unexpected synthetic dump")
    print("PASS SYNTHETIC_POSTGRES_DUMP", flush=True)
    gpg = ["gpg","--homedir",str(gnupg),"--batch","--no-tty","--pinentry-mode","loopback","--passphrase-file",str(key)]
    encrypted = run(gpg + ["--cipher-algo","AES256","--symmetric","--output","-"],dump).stdout
    exclusive_write(archive, encrypted)
    print("PASS ENCRYPTED_OFF_HOST_ARCHIVE", flush=True)
    restored = run(gpg + ["--decrypt"],archive.read_bytes()).stdout
    if hashlib.sha256(restored).digest() != hashlib.sha256(dump).digest():
        raise RuntimeError("archive mismatch")
    print("PASS DECRYPTED_HASH_MATCH", flush=True)
    corrupt = run(gpg + ["--decrypt"],encrypted[:-30],check=False)
    if corrupt.returncode == 0:
        raise RuntimeError("corrupted archive accepted")
    print("PASS TRUNCATED_ARCHIVE_REJECTED", flush=True)
    name = "platform-m6-restore-" + token
    created = False
    try:
        run(["docker.exe","run","-d","--name",name,"--network","none","--memory","512m","--cpus","0.5","--label","platform.m6=synthetic-restore","-e","POSTGRES_HOST_AUTH_METHOD=trust",IMAGE],timeout=150)
        created = True
        for _ in range(40):
            r = run(["docker.exe","exec",name,"pg_isready","-h","127.0.0.1","-U","postgres"],check=False,timeout=10)
            if r.returncode == 0:
                break
            time.sleep(1)
        else:
            raise RuntimeError("restore database not ready")
        run(["docker.exe","exec",name,"psql","-U","postgres","-v","ON_ERROR_STOP=1","-c","CREATE DATABASE m6_restore"])
        run(["docker.exe","exec",name,"psql","-U","postgres","-d","m6_restore","-v","ON_ERROR_STOP=1","-c","CREATE EXTENSION vector"])
        run(["docker.exe","exec","-i",name,"pg_restore","-U","postgres","-d","m6_restore","--no-owner","--no-privileges","--exit-on-error"],restored)
        out = run(["docker.exe","exec",name,"psql","-U","postgres","-d","m6_restore","-qAt","-v","ON_ERROR_STOP=1","-c","SELECT embedding <-> '[1,2,3]'::vector FROM public.m5_probe WHERE id=1"]).stdout.strip()
        if out != b"0":
            raise RuntimeError("restored vector mismatch")
        print("PASS ISOLATED_POSTGRES_VECTOR_RESTORE",flush=True)
    finally:
        if created:
            run(["docker.exe","rm","-f","-v",name])
            print("PASS TEMPORARY_CONTAINER_REMOVED",flush=True)
    print("M6_LAB_PASS archive_bytes="+str(len(encrypted)),flush=True)

if __name__ == "__main__":
    main()
