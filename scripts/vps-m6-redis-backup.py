#!/usr/bin/env python3
"""Bounded online capture of stable Redis multipart AOF; no stop or mutation."""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import stat
import sys

_spec = importlib.util.spec_from_file_location(
    "pg", Path(__file__).with_name("vps-m6-postgres-backup.py"))
pg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pg)
common = pg.common
IMAGE = "redis:7.4-alpine@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe"
ROOT = Path("/var/lib/platform-data/m5/redis")
MANIFEST = "appendonly.aof.manifest"
MAX_TOTAL = 48 * 1024 * 1024
MAX_MANIFEST = 4096
EXPECTED_ARGS = ["redis-server", "--aclfile", "/etc/redis-acl/users.acl",
    "--appendonly", "yes", "--appendfsync", "everysec", "--maxmemory", "128mb",
    "--maxmemory-policy", "noeviction", "--dir", "/data"]


def manifest_names(data):
    if not data or len(data) > MAX_MANIFEST:
        raise ValueError("invalid AOF manifest size")
    rows = []
    for line in data.decode("ascii").splitlines():
        match = re.fullmatch(
            r"file (appendonly\.aof\.([1-9][0-9]{0,8})\.(base\.rdb|incr\.aof)) seq ([1-9][0-9]{0,8}) type ([bi])", line)
        if not match or match[2] != match[4] or (match[3] == "base.rdb") != (match[5] == "b"):
            raise ValueError("unsupported AOF manifest member")
        rows.append((match[1], int(match[2]), match[5]))
    if (not 2 <= len(rows) <= 32 or rows[0][2] != "b"
            or any(row[2] != "i" for row in rows[1:])
            or any(a[1] >= b[1] for a, b in zip(rows[1:], rows[2:]))
            or len({row[0] for row in rows}) != len(rows)):
        raise ValueError("unexpected AOF topology")
    return [row[0] for row in rows]


def signature(info):
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("unsafe AOF file")
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def stat_member(directory, name):
    return signature(os.stat(name, dir_fd=directory, follow_symlinks=False))


def read_member(directory, name, limit, expected):
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    with os.fdopen(fd, "rb") as f:
        if signature(os.fstat(f.fileno())) != expected or expected[2] > limit:
            raise ValueError("unsafe or oversized AOF member")
        data = f.read(limit + 1)
        if len(data) != expected[2] or signature(os.fstat(f.fileno())) != expected:
            raise ValueError("AOF changed during read")
        return data


def snapshot(root):
    directory = root / "appendonlydir"
    if root.resolve(strict=True) != root or directory.resolve(strict=True) != directory:
        raise ValueError("unexpected Redis source path")
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        first = stat_member(fd, MANIFEST)
        manifest = read_member(fd, MANIFEST, MAX_MANIFEST, first)
        names = manifest_names(manifest)
        expected = {MANIFEST, *names}
        if set(os.listdir(fd)) != expected:
            raise ValueError("rewrite or unrecognized AOF member present")
        before = {name: stat_member(fd, name) for name in expected}
        if before[MANIFEST] != first or sum(x[2] for x in before.values()) > MAX_TOTAL:
            raise ValueError("AOF manifest changed or archive too large")
        data = {name: read_member(fd, name, MAX_TOTAL, before[name]) for name in names}
        if not re.match(rb"REDIS[0-9]{4}", data[names[0]]):
            raise ValueError("invalid RDB header")
        if (set(os.listdir(fd)) != expected
                or {name: stat_member(fd, name) for name in expected} != before
                or read_member(fd, MANIFEST, MAX_MANIFEST, first) != manifest):
            raise ValueError("AOF changed during capture")
        current = directory.stat(follow_symlinks=False)
        opened = os.fstat(fd)
        if (current.st_dev, current.st_ino) != (opened.st_dev, opened.st_ino):
            raise ValueError("AOF directory replaced")
        return {"appendonlydir/" + name: value for name, value in {MANIFEST: manifest, **data}.items()}
    finally:
        os.close(fd)


def get(resource, name, namespaced=True):
    args = pg.KUBECTL + (["-n", "data"] if namespaced else [])
    return json.loads(pg.bounded_command(args + ["get", resource, name, "-o", "json"], 262144, 20))


def verify_workload():
    sts = get("statefulset", "platform-redis")
    pod = get("pod", "platform-redis-0")
    pvc = get("pvc", "redis-data")
    pv = get("pv", "m5-redis", False)
    containers = sts["spec"]["template"]["spec"]["containers"]
    actual = pod["spec"]["containers"]
    status = pod["status"]["containerStatuses"]
    if (sts["spec"]["replicas"] != 1 or sts["status"].get("readyReplicas") != 1
            or len(containers) != 1 or len(actual) != 1 or len(status) != 1
            or any(c["image"] != IMAGE or c["args"] != EXPECTED_ARGS for c in [containers[0], actual[0]])
            or not status[0]["ready"] or pod["spec"]["nodeName"].split(".")[0] != common.HOST
            or pvc["status"]["phase"] != "Bound" or pvc["spec"]["volumeName"] != "m5-redis"
            or pv["status"]["phase"] != "Bound"
            or pv["spec"]["local"]["path"] != str(ROOT)
            or pv["spec"]["claimRef"]["uid"] != pvc["metadata"]["uid"]
            or pv["spec"]["claimRef"]["name"] != "redis-data"
            or pv["spec"]["claimRef"]["namespace"] != "data"
            or not any(x.get("uid") == sts["metadata"]["uid"] for x in pod["metadata"]["ownerReferences"])):
        raise ValueError("unexpected Redis workload")
    if not any(v["name"] == "data" and v.get("persistentVolumeClaim", {}).get("claimName") == "redis-data"
               for v in pod["spec"]["volumes"]):
        raise ValueError("unexpected Redis volume")
    if not any(v["name"] == "data" and v["mountPath"] == "/data" and not v.get("readOnly", False) and not v.get("subPath") and not v.get("subPathExpr") for v in actual[0]["volumeMounts"]):
        raise ValueError("unexpected Redis mount")
    return (sts["metadata"]["uid"], pod["metadata"]["uid"], pvc["metadata"]["uid"],
            pv["metadata"]["uid"], status[0]["restartCount"], status[0]["containerID"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute-live-redis-capture", action="store_true", required=True)
    parser.add_argument("--writer-state-dir", type=Path, required=True)
    parser.add_argument("--public-keyring", type=Path, required=True)
    parser.add_argument("--recipient", required=True)
    args = parser.parse_args()
    phase = "preflight"
    os.umask(0o077)
    try:
        if os.geteuid() != 0 or socket.gethostname().split(".")[0] != common.HOST:
            raise ValueError("requires designated VPS root")
        writer = common.private_dir(args.writer_state_dir)
        keyring = common.private_dir(args.public_keyring)
        if writer.is_relative_to(keyring) or keyring.is_relative_to(writer):
            raise ValueError("private directories must be separate")
        with common.transport.writer_lock(writer):
            before = verify_workload()
            phase = "capture"
            started = datetime.now(timezone.utc).isoformat()
            files = snapshot(ROOT)
            if verify_workload() != before:
                raise ValueError("Redis workload changed during capture")
            # ACL is owned by the K3s Secret and is NOT read/exported by this collector.
            files["inventory.json"] = json.dumps({"image": IMAGE, "acl_source": "data/m5-redis-acl",
                "capture": "stable-on-disk-multipart-aof", "appendfsync": "everysec"},
                sort_keys=True).encode()
            phase = "encrypt"
            ct = common.encrypt(common.make_archive(files, IMAGE, started, "redis-aof"), keyring, args.recipient)
            phase = "publication"
            result = common.store_local(writer, ct, prefix="redis")
            print(json.dumps({"result": "PASS_REDIS_AOF_ENCRYPTED_CAPTURE", "file": result.name,
                "bytes": len(ct), "sha256": common.digest(ct), "members": len(files),
                "external_verified": False, "restore_verified": False}, sort_keys=True))
        return 0
    except Exception as exc:
        print("FAIL_REDIS_BACKUP phase=" + phase + " type=" + type(exc).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
