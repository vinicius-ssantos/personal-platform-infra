#!/usr/bin/env python3
"""M6 preparatory R2 ciphertext transport; does not collect production data."""
import argparse
from contextlib import contextmanager
import hashlib
import os
from pathlib import Path
import re
import subprocess
import stat
import uuid

MAX_BYTES = 10 * 1024 * 1024
PREFIX = "vps-m6/synthetic/"
FP = re.compile(r"^(?:[0-9A-F]{40}|[0-9A-F]{64})$")
ACCOUNT = re.compile(r"^[0-9a-f]{32}$")
BUCKET = re.compile(r"^[a-z0-9][a-z0-9-]{1,61}[a-z0-9]$")

def sha(data):
    return hashlib.sha256(data).hexdigest()

def encrypt(data, recipient, home):
    if not FP.fullmatch(recipient):
        raise ValueError("full uppercase recovery key fingerprint required")
    if not data or len(data) > MAX_BYTES:
        raise ValueError("synthetic input size refused")
    # Use an explicitly provisioned keyring. Never import a secret key here.
    # Reject a keyring containing secret keys; recovery custody is separate.
    base = ["gpg", "--homedir", str(home), "--batch", "--no-tty"]
    check = subprocess.run(base + ["--with-colons", "--list-secret-keys"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=True)
    if any(line.startswith(b"sec:") for line in check.stdout.splitlines()):
        raise ValueError("backup keyring contains secret keys")
    p = subprocess.run(base + ["--trust-model", "always", "--recipient", recipient,
                               "--encrypt", "--output", "-"],
                       input=data, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=60, check=True)
    if not p.stdout:
        raise RuntimeError("encryption produced no data")
    return p.stdout

# Decimal GB, leaving headroom below R2's advertised 10 GB-month.
BUCKET_BUDGET_BYTES = 8_000_000_000
MAX_LIST_PAGES = 10

@contextmanager
def writer_lock(state_dir):
    """Serialize cooperating writers on one Linux host and one private directory.

    Never unlink the lock: doing so would allow another process to lock a
    different inode while the first writer is still active.
    """
    import fcntl
    directory = os.open(state_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(directory)
        if info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise ValueError("writer state directory must be private and owned by writer")
        fd = os.open("r2-writer.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW |
                     os.O_NONBLOCK, 0o600, dir_fd=directory)
        try:
            info = os.fstat(fd)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid()
                    or info.st_mode & 0o077 or info.st_nlink != 1):
                raise ValueError("unsafe writer lock file")
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RuntimeError("R2 writer already active; upload refused") from exc
            yield
        finally:
            os.close(fd)
    finally:
        os.close(directory)


def require_upload_budget(client, bucket, size):
    """Bound writes by current whole-bucket object sizes. Fail closed on errors.

    Requires one serialized writer. Does not measure account-wide GB-month,
    unfinished multipart uploads, or concurrent writes by other credentials.
    Never delete existing recovery points to make room.
    """
    if type(size) is not int or not 0 < size <= BUCKET_BUDGET_BYTES:
        raise ValueError("invalid R2 upload size")
    used = 0
    token = None
    seen = set()
    for _ in range(MAX_LIST_PAGES):
        params = {"Bucket": bucket, "MaxKeys": 1000}
        if token is not None:
            params["ContinuationToken"] = token
        page = client.list_objects_v2(**params)
        truncated = page.get("IsTruncated")
        if not isinstance(truncated, bool):
            raise RuntimeError("invalid R2 inventory response")
        contents = page.get("Contents", [])
        if not isinstance(contents, list):
            raise RuntimeError("invalid R2 inventory contents")
        for obj in contents:
            if not isinstance(obj, dict):
                raise RuntimeError("invalid R2 inventory object")
            value = obj.get("Size")
            if type(value) is not int or value < 0:
                raise RuntimeError("invalid R2 object size")
            used += value
            if used + size > BUCKET_BUDGET_BYTES:
                raise RuntimeError("R2 operational storage budget exceeded; upload refused")
        if not truncated:
            return used
        token = page.get("NextContinuationToken")
        if not isinstance(token, str) or not token or token in seen:
            raise RuntimeError("invalid R2 inventory pagination")
        seen.add(token)
    raise RuntimeError("R2 inventory page limit reached; upload refused")

def transfer(client, bucket, ciphertext):
    if not BUCKET.fullmatch(bucket):
        raise ValueError("invalid dedicated bucket")
    if not ciphertext or len(ciphertext) > MAX_BYTES + 65536:
        raise ValueError("invalid ciphertext size")
    require_upload_budget(client, bucket, len(ciphertext))
    key = PREFIX + uuid.uuid4().hex + ".gpg"
    digest = sha(ciphertext)
    # Unique immutable-by-convention object; no delete or prune permission needed.
    client.put_object(Bucket=bucket, Key=key, Body=ciphertext,
                      ContentType="application/octet-stream",
                      Metadata={"sha256": digest, "scope": "synthetic"})
    resp = client.get_object(Bucket=bucket, Key=key)
    stream = resp["Body"]
    try:
        downloaded = stream.read(MAX_BYTES + 65537)
    finally:
        stream.close()
    if sha(downloaded) != digest or resp.get("Metadata", {}).get("sha256") != digest:
        raise RuntimeError("ciphertext round-trip integrity failure")
    return key, digest

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--synthetic-input", required=True, type=Path)
    p.add_argument("--recipient", required=True)
    p.add_argument("--public-keyring", required=True, type=Path)
    p.add_argument("--writer-state-dir", required=True, type=Path,
                   help="existing private local directory shared by all cooperating writers")
    p.add_argument("--execute-synthetic-upload", action="store_true", required=True)
    args = p.parse_args()
    account = os.environ.get("R2_ACCOUNT_ID", "")
    bucket = os.environ.get("R2_BUCKET", "")
    access = os.environ.get("R2_ACCESS_KEY_ID", "")
    secret = os.environ.get("R2_SECRET_ACCESS_KEY", "")
    if not ACCOUNT.fullmatch(account) or not BUCKET.fullmatch(bucket) or not access or not secret:
        raise SystemExit("dedicated R2 configuration missing or invalid")
    if args.synthetic_input.is_symlink() or not args.synthetic_input.is_file():
        raise SystemExit("input must be a regular synthetic file")
    if args.synthetic_input.stat().st_size > MAX_BYTES:
        raise SystemExit("input size refused")
    ciphertext = encrypt(args.synthetic_input.read_bytes(), args.recipient, args.public_keyring)
    import boto3
    from botocore.config import Config
    client = boto3.client("s3", endpoint_url=f"https://{account}.r2.cloudflarestorage.com",
                          region_name="auto", aws_access_key_id=access,
                          aws_secret_access_key=secret,
                          config=Config(signature_version="s3v4", connect_timeout=10,
                                        read_timeout=30, retries={"max_attempts": 2}))
    with writer_lock(args.writer_state_dir):
        key, digest = transfer(client, bucket, ciphertext)
    print("PASS R2_CIPHERTEXT_ROUNDTRIP", key, digest)

if __name__ == "__main__":
    main()
