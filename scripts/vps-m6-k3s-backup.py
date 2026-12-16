#!/usr/bin/env python3
"""Explicit, bounded K3s SQLite backup preparation; never restores or schedules."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid

spec = importlib.util.spec_from_file_location(
    "m6_r2", Path(__file__).with_name("vps-m6-r2-transport.py"))
transport = importlib.util.module_from_spec(spec)
spec.loader.exec_module(transport)

MAX_DB = 48 * 1024 * 1024
MAX_CONFIG = 128 * 1024
MAX_CONFIG_FILES = 32
MAX_ARCHIVE = 64 * 1024 * 1024
MAX_CIPHERTEXT = MAX_ARCHIVE + 1024 * 1024
MAX_LOCAL = 512 * 1024 * 1024
BUCKET = "personal-platform-backups"
R2_ACCOUNT = "e14ea0ad3458ee477f1d8cad7d9f4284"
PREFIX = "vps-m6/recovery/k3s/"
HOST = "srv2278915"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def private_dir(path):
    path = Path(path)
    if path.is_symlink():
        raise ValueError("private directory must not be a symlink")
    info = path.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("private directory required")
    return path.resolve(strict=True)


def bounded_read(path, root, limit):
    root = Path(root).resolve(strict=True)
    path = Path(path).resolve(strict=True)
    if not path.is_relative_to(root):
        raise ValueError("source escapes designated root")
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > limit:
            raise ValueError("unexpected source type or size")
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError("source size limit exceeded")
        return data


def recovery_files(data_root, config_root, unit_root):
    server = data_root / "server"
    token = bounded_read(server / "token", server, MAX_CONFIG)
    if not token.strip():
        raise ValueError("server token absent")
    result = {"server/token": token}
    # Explicit allowlist, not a recursive /etc or credential-store export.
    for root, names, directory, suffixes, archive_prefix in (
        (config_root, ("config.yaml", "registries.yaml"), "config.yaml.d", (".yaml", ".yml"), "etc/rancher/k3s"),
        (unit_root, ("k3s.service", "k3s.service.env"), "k3s.service.d", (".conf",), "etc/systemd/system"),
    ):
        if not root.is_dir() or root.is_symlink():
            raise ValueError("configuration root absent or unsafe")
        candidates = [root / name for name in names]
        extra = root / directory
        if extra.exists() or extra.is_symlink():
            if not extra.is_dir() or extra.is_symlink():
                raise ValueError("unsafe configuration directory")
            candidates.extend(sorted(p for p in extra.iterdir() if p.suffix in suffixes))
        for path in candidates:
            if not (path.exists() or path.is_symlink()):
                continue
            result[archive_prefix + "/" + path.relative_to(root).as_posix()] = bounded_read(path, root, MAX_CONFIG)
            if len(result) > MAX_CONFIG_FILES:
                raise ValueError("configuration file count exceeded")
    if not result.get("etc/systemd/system/k3s.service"):
        raise ValueError("standard systemd unit required; review alternate installation")
    # Refuse nonstandard datastore/config overrides rather than exporting stale data.
    unsupported = (b"datastore-endpoint", b"K3S_DATASTORE_ENDPOINT", b"--cluster-init",
                   b"cluster-init:", b"K3S_CLUSTER_INIT", b"--data-dir", b"data-dir:",
                   b"K3S_DATA_DIR", b"K3S_CONFIG_FILE", b"--config ", b"--config=")
    for name, data in result.items():
        if name != "server/token" and any(flag in data for flag in unsupported):
            raise ValueError("nonstandard K3s configuration requires qualification")
    return result


def snapshot_db(source, target):
    if source.is_symlink() or not source.is_file():
        raise ValueError("expected regular SQLite datastore")
    deadline = time.monotonic() + 90
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)) as src:
        src.execute("PRAGMA query_only=ON")
        page_size = src.execute("PRAGMA page_size").fetchone()[0]
        page_count = src.execute("PRAGMA page_count").fetchone()[0]
        if page_size * page_count > MAX_DB:
            raise ValueError("SQLite source exceeds operational limit")
        def progress(status, remaining, total):
            if total * page_size > MAX_DB or time.monotonic() > deadline:
                raise RuntimeError("SQLite snapshot limit or deadline exceeded")
        with closing(sqlite3.connect(target, timeout=10)) as dst:
            src.backup(dst, pages=128, progress=progress, sleep=0.05)
    if target.stat().st_size > MAX_DB:
        raise ValueError("SQLite snapshot exceeds operational limit")
    with closing(sqlite3.connect(target.resolve().as_uri() + "?mode=ro", uri=True, timeout=10)) as db:
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("SQLite integrity check failed")
        if db.execute("SELECT count(*) FROM kine").fetchone()[0] <= 0:
            raise RuntimeError("Kine table empty")


def make_archive(files, version, captured_at):
    manifest = {
        "schema": 1, "asset": "k3s-sqlite", "version": version,
        "captured_at": captured_at,
        "members": {name: {"bytes": len(data), "sha256": digest(data)}
                    for name, data in sorted(files.items())},
    }
    payloads = dict(files, **{"manifest.json": json.dumps(manifest, sort_keys=True).encode()})
    if sum(len(x) for x in payloads.values()) > MAX_ARCHIVE - 1024 * 1024:
        raise ValueError("archive limit exceeded")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT) as archive:
        for name, data in sorted(payloads.items()):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o600
            archive.addfile(info, io.BytesIO(data))
    if buf.tell() > MAX_ARCHIVE:
        raise ValueError("archive limit exceeded")
    return buf.getvalue()


def encrypt(data, home, recipient):
    if not transport.FP.fullmatch(recipient):
        raise ValueError("full recovery fingerprint required")
    if not 0 < len(data) <= MAX_ARCHIVE:
        raise ValueError("archive size refused")
    home = private_dir(home)
    # Explicit environment: do not hand S3 credentials to GPG subprocesses.
    env = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"}
    base = ["/usr/bin/gpg", "--no-options", "--homedir", str(home),
            "--batch", "--no-tty"]
    check = subprocess.run(base + ["--with-colons", "--list-secret-keys"],
                           env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           check=True, timeout=20)
    if any(line.startswith((b"sec:", b"ssb:")) for line in check.stdout.splitlines()):
        raise ValueError("writer keyring contains secret keys")
    out = subprocess.run(base + ["--trust-model", "always", "--recipient", recipient,
                                 "--compress-algo", "none", "--encrypt", "--output", "-"],
                         env=env, input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         timeout=90, check=True).stdout
    if not 0 < len(out) <= MAX_CIPHERTEXT:
        raise ValueError("ciphertext size refused")
    return out


def capture(data_root, config_root, unit_root, state_dir, home, recipient, version):
    state_dir = private_dir(state_dir)
    if shutil.disk_usage(state_dir).free < 2 * MAX_ARCHIVE:
        raise ValueError("insufficient local free space")
    if (data_root / "server/db/etcd").exists():
        raise ValueError("etcd is not supported by SQLite collector")
    before = recovery_files(data_root, config_root, unit_root)
    captured_at = datetime.now(timezone.utc).isoformat()
    with tempfile.TemporaryDirectory(prefix=".k3s-snapshot-", dir=state_dir) as tmp:
        target = Path(tmp) / "state.db"
        snapshot_db(data_root / "server/db/state.db", target)
        if recovery_files(data_root, config_root, unit_root) != before:
            raise RuntimeError("token or configuration changed during capture")
        before["server/db/state.db"] = bounded_read(target, Path(tmp), MAX_DB)
        plaintext = make_archive(before, version, captured_at)
        return encrypt(plaintext, home, recipient)


def store_local(state_dir, ciphertext):
    if not 0 < len(ciphertext) <= MAX_CIPHERTEXT:
        raise ValueError("ciphertext size refused")
    state_dir = private_dir(state_dir)
    used = 0
    for path in state_dir.iterdir():
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError("unexpected entry in private writer directory")
        used += info.st_size
    if used + len(ciphertext) > MAX_LOCAL:
        raise RuntimeError("local ciphertext budget exceeded; do not prune blindly")
    name = "k3s-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex + ".tar.gpg"
    output = state_dir / name
    fd, temp = tempfile.mkstemp(prefix=".k3s-cipher-", dir=state_dir)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(ciphertext)
            stream.flush()
            os.fsync(stream.fileno())
        # No replacement of an existing recovery point, even on collision.
        os.link(temp, output)
        dirfd = os.open(state_dir, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        os.unlink(temp)
    return output


def upload(client, ciphertext, name):
    if not re.fullmatch(r"k3s-\d{8}T\d{6}Z-[0-9a-f]{32}\.tar\.gpg", name):
        raise ValueError("invalid recovery object name")
    if not 0 < len(ciphertext) <= MAX_CIPHERTEXT:
        raise ValueError("ciphertext size refused")
    key = PREFIX + name
    sha = digest(ciphertext)
    transport.require_upload_budget(client, BUCKET, len(ciphertext))
    client.put_object(Bucket=BUCKET, Key=key, Body=ciphertext,
                      IfNoneMatch="*", ContentType="application/octet-stream",
                      Metadata={"sha256": sha, "scope": "k3s-sqlite"})
    response = client.get_object(Bucket=BUCKET, Key=key)
    stream = response["Body"]
    try:
        if response.get("ContentLength") != len(ciphertext):
            raise RuntimeError("R2 length mismatch")
        h = hashlib.sha256()
        received = 0
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            received += len(chunk)
            if received > len(ciphertext):
                raise RuntimeError("R2 response size exceeded")
            h.update(chunk)
        if received != len(ciphertext) or h.hexdigest() != sha or response.get("Metadata", {}).get("sha256") != sha:
            raise RuntimeError("R2 ciphertext verification failed")
    finally:
        stream.close()
    return {"object": key, "sha256": sha, "bytes": received}


def r2_client():
    account = os.environ.get("R2_ACCOUNT_ID", "")
    access = os.environ.get("R2_ACCESS_KEY_ID", "")
    secret = os.environ.get("R2_SECRET_ACCESS_KEY", "")
    if account != R2_ACCOUNT or not access or not secret:
        raise ValueError("dedicated R2 configuration required")
    import boto3
    from botocore.config import Config
    return boto3.client("s3", endpoint_url=f"https://{account}.r2.cloudflarestorage.com",
                        region_name="auto", aws_access_key_id=access,
                        aws_secret_access_key=secret,
                        config=Config(signature_version="s3v4", connect_timeout=10,
                                      read_timeout=45, retries={"max_attempts": 1}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute-live-k3s-capture", action="store_true", required=True)
    parser.add_argument("--writer-state-dir", type=Path, required=True)
    parser.add_argument("--public-keyring", type=Path, required=True)
    parser.add_argument("--recipient", required=True)
    parser.add_argument("--upload-r2", action="store_true")
    args = parser.parse_args()
    phase = "preflight"
    os.umask(0o077)
    try:
        if os.geteuid() != 0 or socket.gethostname().split(".")[0] != HOST:
            raise ValueError("requires root on designated VPS")
        # Fixed installed binary and source roots. No arbitrary command/path export.
        ver = subprocess.run(["/usr/local/bin/k3s", "--version"],
                             env={"PATH": "/usr/bin:/bin"}, check=True,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             timeout=10).stdout.decode().splitlines()[0]
        if not re.fullmatch(r"k3s version v1\.36\.1\+k3s1 \([0-9a-f]+\)", ver):
            raise ValueError("unexpected K3s version; requalify before collecting")
        subprocess.run(["/usr/bin/systemctl", "is-active", "--quiet", "k3s"],
                       env={"PATH": "/usr/bin:/bin"}, check=True,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=10)
        nodes = json.loads(subprocess.run(
            ["/usr/local/bin/k3s", "kubectl", "--kubeconfig=/etc/rancher/k3s/k3s.yaml",
             "get", "nodes", "-o", "json"],
            env={"PATH": "/usr/bin:/bin"}, check=True, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, timeout=15).stdout)["items"]
        if (len(nodes) != 1 or nodes[0]["metadata"]["name"].split(".")[0] != HOST
                or nodes[0]["status"]["nodeInfo"]["kubeletVersion"] != "v1.36.1+k3s1"
                or not any(c["type"] == "Ready" and c["status"] == "True"
                           for c in nodes[0]["status"]["conditions"])):
            raise ValueError("unexpected K3s node topology or readiness")
        state = private_dir(args.writer_state_dir)
        if private_dir(args.public_keyring).is_relative_to(state):
            raise ValueError("public keyring must be outside writer state directory")
        with transport.writer_lock(state):
            client = r2_client() if args.upload_r2 else None
            phase = "capture"
            ciphertext = capture(Path("/var/lib/rancher/k3s"), Path("/etc/rancher/k3s"),
                                 Path("/etc/systemd/system"), state, args.public_keyring,
                                 args.recipient, ver)
            phase = "local-publication"
            output = store_local(state, ciphertext)
            evidence = {"result": "PASS_K3S_ENCRYPTED_CAPTURE", "file": output.name,
                        "bytes": len(ciphertext), "sha256": digest(ciphertext),
                        "external_verified": False}
            if client is not None:
                phase = "R2-roundtrip"
                evidence.update(upload(client, ciphertext, output.name))
                evidence["external_verified"] = True
            print(json.dumps(evidence, sort_keys=True))
        return 0
    except Exception as exc:
        # Never serialize subprocess output, database contents, or secret values.
        print(f"FAIL_K3S_BACKUP phase={phase} type={type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
