#!/usr/bin/env python3
"""Captura Redis AOF/ACL estável, sem pausa nem escrita na origem."""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import sys

spec = importlib.util.spec_from_file_location(
    "pg_capture", Path(__file__).with_name("vps-m6-postgres-backup.py"))
pg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pg)
common = pg.common

IMAGE = "redis:7.4-alpine@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe"
EXEC = pg.KUBECTL + ["-n", "data", "exec", "platform-redis-0", "--"]
ROOT = "/data/appendonlydir/"
MANIFEST = "appendonly.aof.manifest"
MAX_FILES = 32
MAX_TOTAL = 48 * 1024 * 1024
LINE = re.compile(r"file (appendonly\.aof\.([1-9][0-9]{0,9})\.(base\.(?:rdb|aof)|incr\.aof)) seq ([1-9][0-9]{0,9}) type ([bi])")


def parse_manifest(raw):
    """Aceita somente arquivos ativos com nome/seq/tipo coerentes."""
    lines = raw.decode("ascii").splitlines()
    if not 1 <= len(lines) <= MAX_FILES:
        raise ValueError("unexpected AOF manifest size")
    names = []
    sequence = {"b": 0, "i": 0}
    for line in lines:
        m = LINE.fullmatch(line)
        if not m:
            raise ValueError("unexpected AOF manifest entry")
        name, file_seq, suffix, seq, kind = m.groups()
        if (file_seq != seq or int(seq) <= sequence[kind] or name in names
                or (kind == "b") != suffix.startswith("base.")
                or kind == "b" and (sequence["b"] or names)):
            raise ValueError("inconsistent AOF manifest")
        sequence[kind] = int(seq)
        names.append(name)
    if not sequence["i"]:
        raise ValueError("active incremental AOF missing")
    return names


def read_file(path, limit):
    return pg.bounded_command(EXEC + ["cat", path], limit, 15)


def workload():
    objects = json.loads(pg.bounded_command(
        pg.KUBECTL + ["-n", "data", "get", "sts/platform-redis",
                      "pod/platform-redis-0", "-o", "json"], 262144, 15))
    sts, pod = sorted(objects["items"], key=lambda x: x["kind"], reverse=True)
    container = pod["spec"]["containers"]
    status = pod["status"]["containerStatuses"]
    if (sts["kind"] != "StatefulSet" or pod["kind"] != "Pod"
            or sts["spec"]["replicas"] != 1
            or sts["status"].get("readyReplicas") != 1
            or len(container) != 1 or container[0]["image"] != IMAGE
            or len(status) != 1 or not status[0]["ready"]
            or not status[0].get("containerID")
            or pod["status"]["phase"] != "Running"):
        raise ValueError("unexpected Redis workload")
    args = container[0]["args"]
    required = {"--aclfile": "/etc/redis-acl/users.acl",
                "--appendonly": "yes", "--appendfsync": "everysec", "--dir": "/data"}
    if args[0] != "redis-server" or len(args[1:]) % 2:
        raise ValueError("unexpected Redis invocation")
    actual = dict(zip(args[1::2], args[2::2]))
    if (len(actual) * 2 != len(args[1:])
            or any(actual.get(k) != v for k, v in required.items())
            or actual.get("--appenddirname", "appendonlydir") != "appendonlydir"
            or actual.get("--appendfilename", "appendonly.aof") != "appendonly.aof"):
        raise ValueError("unexpected Redis configuration")
    return (pod["metadata"]["uid"], status[0]["containerID"],
            status[0]["restartCount"], tuple(args))


def capture(read=read_file, identity=workload):
    first_identity = identity()
    manifest = read(ROOT + MANIFEST, 16384)
    names = parse_manifest(manifest)
    source = {"appendonlydir/" + MANIFEST: manifest}
    for name in names:
        remaining = MAX_TOTAL - sum(map(len, source.values()))
        if remaining <= 0:
            raise ValueError("capture exceeds limit")
        data = read(ROOT + name, min(16 * 1024 * 1024, remaining))
        if name.endswith(".base.rdb") and not data.startswith(b"REDIS"):
            raise ValueError("invalid RDB header")
        source["appendonlydir/" + name] = data
    acl = read("/etc/redis-acl/users.acl", 262144)
    if not acl.strip():
        raise ValueError("missing ACL")
    source["config/users.acl"] = acl
    if sum(map(len, source.values())) > MAX_TOTAL:
        raise ValueError("capture exceeds limit")
    # Duas leituras idênticas, manifesto novamente no fim, mesmo processo.
    # Rejeitar alterações e não alegar snapshot transacional sob escrita.
    for name, data in source.items():
        path = "/etc/redis-acl/users.acl" if name == "config/users.acl" else ROOT + name.split("/", 1)[1]
        if read(path, max(1, len(data))) != data:
            raise RuntimeError("source changed during capture")
    if read(ROOT + MANIFEST, 16384) != manifest or identity() != first_identity:
        raise RuntimeError("Redis identity or manifest changed")
    return source


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--execute-live-redis-capture", action="store_true", required=True)
    p.add_argument("--writer-state-dir", type=Path, required=True)
    p.add_argument("--public-keyring", type=Path, required=True)
    p.add_argument("--recipient", required=True)
    args = p.parse_args()
    os.umask(0o077)
    phase = "preflight"
    try:
        if os.geteuid() != 0 or socket.gethostname().split(".")[0] != common.HOST:
            raise ValueError("requires root on designated VPS")
        state = common.private_dir(args.writer_state_dir)
        if common.private_dir(args.public_keyring).is_relative_to(state):
            raise ValueError("public keyring must be separate")
        with common.transport.writer_lock(state):
            phase = "capture"
            started = datetime.now(timezone.utc).isoformat()
            files = capture()
            archive = common.make_archive(files, IMAGE, started, asset="redis-aof")
            phase = "encrypt"
            ct = common.encrypt(archive, args.public_keyring, args.recipient)
            result = common.store_local(state, ct, prefix="redis")
            print(json.dumps({"result": "PASS_REDIS_AOF_ENCRYPTED_CAPTURE",
                              "file": result.name, "bytes": len(ct),
                              "sha256": common.digest(ct), "members": len(files),
                              "external_verified": False, "restore_verified": False},
                             sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"result": "FAIL_REDIS_CAPTURE", "phase": phase,
                          "error": type(exc).__name__}, sort_keys=True), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
