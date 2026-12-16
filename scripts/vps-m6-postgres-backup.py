#!/usr/bin/env python3
"""Bounded, explicit PostgreSQL logical capture; no restore or upload by default."""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import re
import selectors
import socket
import subprocess
import sys
import time

_spec = importlib.util.spec_from_file_location(
    "backup_common", Path(__file__).with_name("vps-m6-k3s-backup.py"))
common = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(common)

IMAGE = "pgvector/pgvector:pg17@sha256:5b07d56d9dff59b4dcfa6bb385f1870c9c4a2f30389bab4444e8d361e0739061"
KUBECTL = ["/usr/local/bin/k3s", "kubectl", "--kubeconfig=/etc/rancher/k3s/k3s.yaml"]
EXEC = KUBECTL + ["-n", "data", "exec", "platform-postgres-0", "--"]
MAX_MEMBER = 16 * 1024 * 1024
MAX_TOTAL = 48 * 1024 * 1024
ENV = {"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"}
DB_NAME = re.compile(r"[a-z][a-z0-9_]{0,62}")


def bounded_command(args, limit=MAX_MEMBER, timeout=60):
    """Collect a bounded byte stream in memory; never print command output."""
    if not 0 < limit <= MAX_TOTAL:
        raise ValueError("invalid capture limit")
    deadline = time.monotonic() + timeout
    data = bytearray()
    with subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          stdin=subprocess.DEVNULL, env=ENV) as proc:
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdout, selectors.EVENT_READ)
                while True:
                    left = deadline - time.monotonic()
                    if left <= 0 or not selector.select(left):
                        raise TimeoutError("capture deadline exceeded")
                    chunk = os.read(proc.stdout.fileno(), min(65536, limit - len(data) + 1))
                    if not chunk:
                        break
                    data.extend(chunk)
                    if len(data) > limit:
                        raise ValueError("capture exceeds bound")
            if proc.wait(timeout=max(0.1, deadline - time.monotonic())) != 0:
                raise RuntimeError("capture command failed")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
    return bytes(data)


def sql(query, database="postgres"):
    return bounded_command(EXEC + [
        "psql", "-X", "-w", "-U", "postgres", "-d", database,
        "-qAt", "-v", "ON_ERROR_STOP=1", "-c", query], 65536, 15).decode().strip()


def inventory():
    raw = sql("SELECT json_build_object('databases',"
              "(SELECT json_agg(datname ORDER BY datname) FROM pg_database WHERE NOT datistemplate AND datallowconn),"
              "'disabled_databases',(SELECT count(*) FROM pg_database WHERE NOT datistemplate AND NOT datallowconn),"
              "'external_tablespaces',(SELECT count(*) FROM pg_tablespace WHERE spcname NOT IN ('pg_default','pg_global')),"
              "'replication_slots',(SELECT count(*) FROM pg_replication_slots),"
              "'roles',(SELECT count(*) FROM pg_roles WHERE rolname NOT LIKE 'pg_%'),"
              "'version',current_setting('server_version_num'))")
    info = json.loads(raw)
    names = info["databases"]
    if (not isinstance(names, list) or not 1 <= len(names) <= 16
            or len(set(names)) != len(names) or any(not DB_NAME.fullmatch(n) for n in names)
            or not {"postgres", "m5_a", "m5_b"}.issubset(names)
            or info["disabled_databases"] or info["external_tablespaces"] or info["replication_slots"]
            or not 170000 <= int(info["version"]) < 180000):
        raise ValueError("unexpected PostgreSQL topology")
    return info


def verify_workload():
    x = json.loads(bounded_command(KUBECTL + ["-n", "data", "get", "statefulset",
                                             "platform-postgres", "-o", "json"], 262144, 15))
    containers = x["spec"]["template"]["spec"]["containers"]
    if (x["spec"]["replicas"] != 1 or x["status"].get("readyReplicas") != 1
            or len(containers) != 1 or containers[0]["image"] != IMAGE):
        raise ValueError("unexpected PostgreSQL workload")
    if sql("SHOW data_directory") != "/var/lib/postgresql/data/pgdata":
        raise ValueError("unexpected PGDATA")


def capture():
    before = inventory()
    files = {}
    def add(name, data):
        if not data or len(data) > MAX_MEMBER or sum(map(len, files.values())) + len(data) > MAX_TOTAL:
            raise ValueError("invalid or oversized capture member")
        files[name] = data
    # Role password verifiers are included only inside encrypted recovery material.
    add("globals.sql", bounded_command(EXEC + ["pg_dumpall", "-w", "-U", "postgres", "--globals-only"]))
    for database in before["databases"]:
        data = bounded_command(EXEC + ["pg_dump", "-w", "-U", "postgres", "-d", database,
                                      "--format=custom", "--create", "--lock-wait-timeout=5s"])
        if not data.startswith(b"PGDMP"):
            raise RuntimeError("invalid PostgreSQL archive")
        add("databases/" + database + ".dump", data)
    root = "/var/lib/postgresql/data/pgdata/"
    for name in ("postgresql.conf", "pg_hba.conf", "pg_ident.conf", "postgresql.auto.conf"):
        add("config/" + name, bounded_command(EXEC + ["cat", root + name], 262144, 15))
    if inventory() != before:
        raise RuntimeError("database topology changed during capture")
    add("inventory.json", json.dumps(before, sort_keys=True).encode())
    return files, before


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--execute-live-postgres-capture", action="store_true", required=True)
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
            verify_workload()
            phase = "capture"
            started = datetime.now(timezone.utc).isoformat()
            files, info = capture()
            archive = common.make_archive(files, info["version"], started,
                                          asset="postgres-logical")
            phase = "encrypt"
            ct = common.encrypt(archive, args.public_keyring, args.recipient)
            result = common.store_local(state, ct, prefix="postgres")
            print(json.dumps({"result": "PASS_POSTGRES_LOGICAL_ENCRYPTED_CAPTURE",
                              "file": result.name, "bytes": len(ct), "sha256": common.digest(ct),
                              "databases": len(info["databases"]), "roles": info["roles"],
                              "external_verified": False, "restore_verified": False},
                             sort_keys=True))
        return 0
    except Exception as exc:
        print(f"FAIL_POSTGRES_BACKUP phase={phase} type={type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
