#!/usr/bin/env python3
"""Create an encrypted online SQLite snapshot; not a complete K3s backup."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import re
import sqlite3
import stat
import subprocess
import tempfile


def snapshot(source, output, keyring, fingerprint, scratch_dir):
    if not re.fullmatch(r"[0-9A-F]{40}|[0-9A-F]{64}", fingerprint):
        raise ValueError("full uppercase fingerprint required")
    source = source.resolve(strict=True)
    if not source.is_file():
        raise ValueError("source must be a regular file")
    keyring = keyring.resolve(strict=True)
    scratch_dir = scratch_dir.resolve(strict=True)
    info = scratch_dir.stat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
        raise ValueError("scratch directory must be private and owned by the process")
    fs = subprocess.run(["stat", "-f", "-c", "%T", str(scratch_dir)],
                        capture_output=True, text=True, check=True)
    if fs.stdout.strip() != "tmpfs":
        raise ValueError("scratch directory must be on tmpfs")
    result = subprocess.run(["gpg", "--homedir", str(keyring), "--batch", "--with-colons",
                             "--list-secret-keys"], capture_output=True, check=True)
    if any(line.startswith(b"sec:") for line in result.stdout.splitlines()):
        raise ValueError("backup keyring must not contain secret keys")
    old = os.umask(0o077)
    try:
        # TemporaryDirectory removes the plaintext on normal and exception exits.
        with tempfile.TemporaryDirectory(prefix="m6-snapshot-", dir=scratch_dir) as tmp:
            dbfile = Path(tmp) / "state.db"
            with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
                with closing(sqlite3.connect(dbfile)) as dst:
                    src.backup(dst)
                    if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                        raise RuntimeError("snapshot integrity check failed")
                    if dst.execute("SELECT count(*) FROM kine").fetchone()[0] <= 0:
                        raise RuntimeError("empty datastore")
            # Exclusive creation prevents replacement of an existing recovery point.
            with output.open("xb") as ciphertext:
                try:
                    subprocess.run(["gpg", "--homedir", str(keyring), "--batch", "--no-tty",
                                    "--trust-model", "always", "--recipient", fingerprint,
                                    "--encrypt", "--output", "-", str(dbfile)],
                                   stdout=ciphertext, stderr=subprocess.PIPE, check=True, timeout=120)
                    if ciphertext.tell() == 0:
                        raise RuntimeError("encryption produced an empty file")
                    ciphertext.flush()
                    os.fsync(ciphertext.fileno())
                except BaseException:
                    ciphertext.close()
                    output.unlink(missing_ok=True)
                    raise
    finally:
        os.umask(old)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--keyring", type=Path, required=True)
    p.add_argument("--fingerprint", required=True)
    p.add_argument("--scratch-dir", type=Path, required=True,
                   help="verified private memory-backed directory for plaintext snapshot")
    a = p.parse_args()
    snapshot(a.source, a.output, a.keyring, a.fingerprint, a.scratch_dir)
