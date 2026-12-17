#!/usr/bin/env python3
"""Run bounded recurring M6 captures and externally verify each artifact."""
import argparse
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import signal
import socket
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

_spec = importlib.util.spec_from_file_location(
    "common", Path(__file__).with_name("vps-m6-k3s-backup.py"))
common = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(common)
ASSETS = {"k3s": ("k3s-sqlite", "--execute-live-k3s-capture"),
          "postgres": ("postgres-logical", "--execute-live-postgres-capture"),
          "redis": ("redis-aof", "--execute-live-redis-capture")}
MAX_ATTEMPTS = 3
INTERVAL = 12 * 3600


def utc():
    return datetime.now(timezone.utc).timestamp()


def save(path, state):
    fd, tmp = tempfile.mkstemp(prefix=".cycle-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        dfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def read_state(path):
    if not path.exists() and not path.is_symlink():
        return {"schema": 1, "assets": {}}
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "r", encoding="utf-8") as f:
        st = os.fstat(f.fileno())
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid()
                or st.st_mode & 0o077 or st.st_size > 256 * 1024):
            raise ValueError("unsafe journal")
        result = json.load(f)
    if result.get("schema") != 1 or not isinstance(result.get("assets"), dict):
        raise ValueError("invalid journal")
    return result


def names(directory, asset):
    pattern = re.compile(asset + r"-\d{8}T\d{6}Z-[0-9a-f]{32}\.tar\.gpg")
    return {p.name for p in directory.iterdir() if pattern.fullmatch(p.name)}


def artifact(directory, name, asset):
    if name not in names(directory, asset):
        raise ValueError("unknown artifact")
    fd = os.open(directory / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if (not stat.S_ISREG(st.st_mode) or st.st_uid != os.geteuid()
                or st.st_mode & 0o077 or st.st_nlink != 1
                or not 0 < st.st_size <= common.MAX_CIPHERTEXT):
            raise ValueError("unsafe ciphertext")
        data = f.read(common.MAX_CIPHERTEXT + 1)
        if len(data) != st.st_size:
            raise ValueError("artifact changed")
    return data


def capture(asset, directory, keyring, recipient):
    _, flag = ASSETS[asset]
    script = Path(__file__).with_name("vps-m6-" + asset + "-backup.py")
    args = [sys.executable, str(script), flag, "--writer-state-dir", str(directory),
            "--public-keyring", str(keyring), "--recipient", recipient]
    # Never pass transport credentials to the capture subprocess or log its output.
    with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, start_new_session=True,
                          env={"PATH": "/usr/bin:/bin", "LANG": "C", "LC_ALL": "C"}) as p:
        try:
            if p.wait(timeout=1200) != 0:
                raise RuntimeError("capture failed")
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            raise


def publication_epoch(asset, name):
    if asset not in ASSETS or not isinstance(name, str):
        raise ValueError("invalid publication identity")
    match = re.fullmatch(asset + r"-(\d{8}T\d{6}Z)-[0-9a-f]{32}\.tar\.gpg", name)
    if not match:
        raise ValueError("invalid publication name")
    return datetime.strptime(match[1], "%Y%m%dT%H%M%SZ").replace(
        tzinfo=timezone.utc).timestamp()


def run_asset(asset, state, journal, directory, do_capture, do_upload, now=utc):
    entries = state["assets"]
    entry = entries.get(asset, {})
    if not isinstance(entry, dict):
        return "invalid"
    if entry.get("status") == "verified":
        try:
            published = publication_epoch(asset, entry.get("file"))
            verified = entry.get("verified_at")
            current = now()
            if (type(verified) not in (int, float) or not math.isfinite(verified)
                    or not math.isfinite(current) or not published <= verified <= current):
                return "invalid"
        except (ValueError, OverflowError, TypeError):
            return "invalid"
        # External verification does not refresh the age of the data point.
        if current - published < INTERVAL:
            return "not_due"
        entry = {"last_verified_at": verified}
    if "status" not in entry:
        entry.update(status="capturing", baseline=sorted(names(directory, asset)),
                     attempts=0)
        entries[asset] = entry
        save(journal, state)

    if entry["attempts"] >= MAX_ATTEMPTS:
        return "blocked"
    entry["attempts"] += 1
    save(journal, state)
    try:
        if entry["status"] == "capturing":
            # Resume after a crash between publication and checkpoint without
            # generating a second point. Only the dedicated writer may capture.
            new = names(directory, asset) - set(entry["baseline"])
            if not new:
                do_capture(asset)
                new = names(directory, asset) - set(entry["baseline"])
            if len(new) != 1:
                raise RuntimeError("ambiguous capture output")
            name = next(iter(new))
            data = artifact(directory, name, asset)
            entry.update(status="pending_upload", file=name, sha256=common.digest(data))
            save(journal, state)
        if entry["status"] != "pending_upload":
            raise ValueError("invalid phase")
        published = publication_epoch(asset, entry["file"])
        if published > now():
            raise ValueError("publication is in the future")
        data = artifact(directory, entry["file"], asset)
        if common.digest(data) != entry["sha256"]:
            raise ValueError("ciphertext hash mismatch")
        scope, _ = ASSETS[asset]
        key = "vps-m6/recovery/" + asset + "/" + entry["file"]
        evidence = do_upload(key, data, entry["sha256"], scope)
        if (evidence["object"] != key or evidence["sha256"] != entry["sha256"]
                or evidence["bytes"] != len(data)):
            raise RuntimeError("invalid transfer evidence")
        verified = now()
        if not math.isfinite(verified) or verified < published:
            raise ValueError("verification clock inconsistent")
        entry.update(status="verified", verified_at=verified, evidence=evidence)
        entry.pop("baseline", None)
        entry.pop("error", None)
        save(journal, state)
        return "verified"
    except Exception as exc:
        entry["error"] = type(exc).__name__
        save(journal, state)
        return "failed"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--execute-live-cycle", action="store_true", required=True)
    p.add_argument("--writer-state-dir", type=Path, required=True)
    p.add_argument("--journal-dir", type=Path, required=True)
    p.add_argument("--public-keyring", type=Path, required=True)
    p.add_argument("--recipient", required=True)
    args = p.parse_args()
    os.umask(0o077)
    try:
        if os.geteuid() != 0 or socket.gethostname().split(".")[0] != common.HOST:
            raise ValueError("requires designated VPS root")
        writer, journal_dir, keyring = map(common.private_dir,
            (args.writer_state_dir, args.journal_dir, args.public_keyring))
        paths = (writer, journal_dir, keyring)
        if any(a.is_relative_to(b) for a in paths for b in paths if a != b) or len(set(paths)) != 3:
            raise ValueError("separate dedicated directories required")
        if not common.transport.FP.fullmatch(args.recipient):
            raise ValueError("invalid fingerprint")
        journal = journal_dir / "cycle.json"
        with common.transport.writer_lock(journal_dir):
            state = read_state(journal)
            client = common.r2_client()
            def upload(key, data, digest, scope):
                with common.transport.writer_lock(writer):
                    return common.transport.put_verified(client, common.BUCKET, key, data,
                        digest, scope, common.MAX_CIPHERTEXT)
            results = {asset: run_asset(asset, state, journal, writer,
                lambda a: capture(a, writer, keyring, args.recipient), upload) for asset in ASSETS}
            print(json.dumps({"result": "backup_cycle", "assets": results}, sort_keys=True))
            return int(any(v not in ("verified", "not_due") for v in results.values()))
    except Exception as exc:
        print("FAIL_BACKUP_CYCLE type=" + type(exc).__name__, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
