#!/usr/bin/env python3
"""Capture and publish an encrypted, bounded RDB from the isolated M8 Gateway Redis."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import uuid
from datetime import datetime, timezone

MAX_RDB = 16 * 1024 * 1024
MAX_CIPHERTEXT = MAX_RDB + 1024 * 1024
HOST = "srv2278915"
IMAGE = "redis:7.4-alpine@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe"
DEPLOYMENT = "m8-gateway-redis"
SECRET_NAME = "cap-m8-gateway-canary-secrets"
RECIPIENT_RE = re.compile(r"^(?:[0-9A-F]{40}|[0-9A-F]{64})$")
RECOVERY_RECIPIENT = "8B7504783D49E6F8B8779A2A35B469F7EAE3226D"
OBJECT_RE = re.compile(r"^vps-m6/recovery/m8-gateway-redis/\d{8}T\d{6}Z-[0-9a-f]{32}\.rdb\.gpg$")
SHA_RE = re.compile(r"^[0-9a-f]{64}$")
KUBECTL = ["/usr/local/bin/k3s", "kubectl"]
SAFE_FAILURE_REASONS = {
    "RDB size limit exceeded", "Redis RDB capture failed",
    "RDB size outside the safe bound", "invalid RDB header",
}


def _m6_helpers(helper_path):
    spec = importlib.util.spec_from_file_location(
        "m8_m6_backup_helpers", helper_path)
    if not spec or not spec.loader:
        raise RuntimeError("M6 transport helper unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


class CaptureFailure(ValueError):
    def __init__(self, exit_code):
        super().__init__("Redis RDB capture failed")
        self.exit_code = exit_code


def verify_deployment(obj):
    meta = obj.get("metadata", {})
    spec = obj.get("spec", {})
    status = obj.get("status", {})
    template = spec.get("template", {})
    pod_spec = template.get("spec", {})
    containers = pod_spec.get("containers", [])
    require(meta.get("name") == DEPLOYMENT and meta.get("namespace") == "mcp",
            "unexpected Redis deployment")
    require(spec.get("replicas") == 1 and status.get("readyReplicas") == 1
            and len(containers) == 1, "Redis must be a single Ready replica")
    container = containers[0]
    require(container.get("image") == IMAGE, "unexpected Redis image")
    require(container.get("args") == ["redis-server", "--bind", "0.0.0.0",
            "--save", "", "--appendonly", "no", "--protected-mode", "yes",
            "--requirepass", "$(REDIS_PASSWORD)"], "unexpected Redis persistence/auth config")
    env = {entry.get("name"): entry for entry in container.get("env", [])}
    password = env.get("REDIS_PASSWORD", {}).get("valueFrom", {}).get("secretKeyRef", {})
    require(password.get("name") == SECRET_NAME and password.get("key") == "REDIS_PASSWORD",
            "Redis auth must come from the expected Secret reference")
    require(not any("hostPath" in volume for volume in pod_spec.get("volumes", [])),
            "host storage is outside this capture scope")
    return True


def validate_rdb(data):
    require(isinstance(data, (bytes, bytearray)) and 9 <= len(data) <= MAX_RDB,
            "RDB size outside the safe bound")
    require(re.match(rb"REDIS[0-9]{4}", data) is not None, "invalid RDB header")
    return hashlib.sha256(data).hexdigest()


def capture_rdb(kubectl=KUBECTL, popen=subprocess.Popen):
    command = kubectl + ["exec", "-n", "mcp", "deployment/" + DEPLOYMENT, "--",
        "sh", "-ec", 'umask 077; test -n "$REDIS_PASSWORD"; '
        'snapshot=$(mktemp /dev/shm/m8-gateway-rdb.XXXXXX); '
        'trap \'rm -f "$snapshot"\' EXIT HUP INT TERM; '
        'export REDISCLI_AUTH="$REDIS_PASSWORD"; '
        'redis-cli --no-auth-warning -h 127.0.0.1 -p 6379 --rdb "$snapshot" >/dev/null; '
        'cat "$snapshot"']
    proc = popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    result = bytearray()
    timer = threading.Timer(60, proc.kill)
    timer.daemon = True
    timer.start()
    try:
        while True:
            chunk = proc.stdout.read(65536)
            if not chunk:
                break
            if len(result) + len(chunk) > MAX_RDB:
                proc.kill()
                raise ValueError("RDB size limit exceeded")
            result.extend(chunk)
        code = proc.wait(timeout=45)
        if code != 0:
            raise CaptureFailure(code)
        validate_rdb(result)
        captured = result
        result = bytearray()
        return captured
    finally:
        timer.cancel()
        for i in range(len(result)):
            result[i] = 0
        if proc.poll() is None:
            proc.kill()
            proc.wait()


def encrypt_rdb(data, keyring, recipient, runner=subprocess.run):
    require(RECIPIENT_RE.fullmatch(recipient) is not None,
            "invalid recovery recipient fingerprint")
    validate_rdb(data)
    base = ["gpg", "--homedir", str(keyring), "--batch", "--no-tty"]
    secret = runner(base + ["--with-colons", "--list-secret-keys"],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    timeout=15, check=True)
    require(not any(line.startswith(b"sec:") for line in secret.stdout.splitlines()),
            "public keyring must not contain private keys")
    public = runner(base + ["--with-colons", "--fingerprint", "--list-public-keys"],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    timeout=15, check=True)
    require(any(line.startswith(b"fpr:") and
                line.decode("ascii", "ignore").split(":")[9] == recipient
                for line in public.stdout.splitlines()),
            "recovery recipient is absent from public keyring")
    encrypted = runner(base + ["--trust-model", "always", "--recipient", recipient,
            "--encrypt", "--output", "-"], input=data, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, timeout=60, check=True).stdout
    require(0 < len(encrypted) <= MAX_CIPHERTEXT, "ciphertext size outside safe bound")
    return encrypted


def download_ciphertext(client, bucket, object_key, destination, private_dir):
    require(OBJECT_RE.fullmatch(object_key) is not None, "invalid M8 recovery object key")
    parent = private_dir(destination.parent)
    target = parent / destination.name
    require(target.parent == parent and not target.is_symlink(),
            "unsafe ciphertext destination")
    response = client.get_object(Bucket=bucket, Key=object_key)
    body = response.get("Body")
    fd = None
    created = False
    try:
        size = response.get("ContentLength")
        metadata = response.get("Metadata", {})
        expected = metadata.get("sha256") if isinstance(metadata, dict) else None
        require(type(size) is int and 0 < size <= MAX_CIPHERTEXT,
                "ciphertext object size outside bound")
        require(isinstance(expected, str) and SHA_RE.fullmatch(expected)
                and metadata.get("scope") == "m8-gateway-redis",
                "ciphertext metadata mismatch")
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                     getattr(os, "O_NOFOLLOW", 0),
                     0o600)
        created = True
        digest = hashlib.sha256()
        count = 0
        while True:
            chunk = body.read(min(1024 * 1024, size - count + 1))
            if not chunk:
                break
            count += len(chunk)
            require(count <= size, "ciphertext response exceeds declared size")
            digest.update(chunk)
            view = memoryview(chunk)
            while view:
                written = os.write(fd, view)
                view = view[written:]
        require(count == size and digest.hexdigest() == expected,
                "ciphertext digest mismatch")
        os.fsync(fd)
        return {"object": object_key, "bytes": count, "sha256": expected}
    except Exception:
        if fd is not None:
            os.close(fd)
            fd = None
        if created:
            try:
                os.unlink(target)
            except FileNotFoundError:
                pass
        raise
    finally:
        if fd is not None:
            os.close(fd)
        if body is not None:
            body.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--execute-live-capture", action="store_true")
    action.add_argument("--download-ciphertext", metavar="OBJECT_KEY")
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--writer-state-dir", type=Path, required=True)
    parser.add_argument("--public-keyring", type=Path)
    parser.add_argument("--m6-helper", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    phase = "preflight"
    data = encrypted = None
    try:
        require(os.geteuid() == 0 and socket.gethostname().split(".")[0] == HOST,
                "capture must run as root on the designated VPS")
        helper_path = args.m6_helper.resolve(strict=True)
        require(helper_path == Path("/etc/vps-m6/scripts/vps-m6-k3s-backup.py"),
                "M6 helper path is not the pinned installed transport")
        helper = _m6_helpers(helper_path)
        writer = helper.private_dir(args.writer_state_dir)
        if args.execute_live_capture:
            require(args.destination is None, "capture does not accept a download destination")
            require(RECIPIENT_RE.fullmatch(RECOVERY_RECIPIENT) is not None,
                    "invalid pinned recovery recipient fingerprint")
            require(args.public_keyring is not None, "capture requires the public keyring")
            keyring = helper.private_dir(args.public_keyring)
        else:
            require(args.destination is not None, "download requires a ciphertext destination")
        with helper.transport.writer_lock(writer):
            if args.download_ciphertext:
                phase = "download"
                result = download_ciphertext(helper.r2_client(), helper.BUCKET,
                    args.download_ciphertext, args.destination, helper.private_dir)
                print(json.dumps({"result": "PASS_M8_REDIS_CIPHERTEXT_DOWNLOADED",
                    **result}, sort_keys=True))
                return 0
            phase = "workload_preflight"
            raw = subprocess.run(KUBECTL + ["get", "deployment", DEPLOYMENT,
                "-n", "mcp", "-o", "json"], stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, timeout=20, check=True).stdout
            require(len(raw) <= 262144, "deployment response exceeded bound")
            verify_deployment(json.loads(raw))
            phase = "capture"
            data = capture_rdb()
            rdb_sha = validate_rdb(data)
            phase = "encrypt"
            encrypted = encrypt_rdb(data, keyring, RECOVERY_RECIPIENT)
            rdb_bytes = len(data)
            for i in range(len(data)):
                data[i] = 0
            data = None
            phase = "upload"
            client = helper.r2_client()
            now = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            object_key = "vps-m6/recovery/m8-gateway-redis/" + now + "-" + uuid.uuid4().hex + ".rdb.gpg"
            cipher_sha = hashlib.sha256(encrypted).hexdigest()
            result = helper.transport.put_verified(client, helper.BUCKET, object_key,
                encrypted, cipher_sha, "m8-gateway-redis", MAX_CIPHERTEXT)
            print(json.dumps({"result": "PASS_M8_REDIS_ENCRYPTED_R2_CAPTURE",
                "object": result["object"], "ciphertext_sha256": result["sha256"],
                "ciphertext_bytes": result["bytes"], "rdb_sha256": rdb_sha,
                "rdb_bytes": rdb_bytes,
                "r2_roundtrip_verified": True}, sort_keys=True))
        return 0
    except Exception as exc:
        result = "FAIL_M8_REDIS_BACKUP phase=" + phase + " type=" + type(exc).__name__
        if isinstance(exc, ValueError) and str(exc) in SAFE_FAILURE_REASONS:
            result += " reason=" + str(exc).replace(" ", "_")
        if isinstance(exc, CaptureFailure):
            result += " exit_code=" + str(exc.exit_code)
        print(result, file=sys.stderr)
        return 1
    finally:
        data = encrypted = None


if __name__ == "__main__":
    raise SystemExit(main())
