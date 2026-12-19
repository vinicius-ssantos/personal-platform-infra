#!/usr/bin/env python3
"""Restore one encrypted M8 OAuth Redis RDB into a disposable no-network Docker container."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

IMAGE = "redis:7.4-alpine@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe"
EXPECTED_CIPHERTEXT_BYTES = 1061
EXPECTED_CIPHERTEXT_SHA256 = "1aa3c49045135fb53174dca2b8909d60cd8e6293a3bd656256680fc495eb4cbf"
EXPECTED_RDB_SHA256 = "52e8c829a1d687240afd21e028616f9db54d7c4bba6f02e83a036864b34da9f6"
RECOVERY_FINGERPRINT = "8B7504783D49E6F8B8779A2A35B469F7EAE3226D"
RECOVERY_KEY_ENV = "VPS_M6_GPG_RECOVERY_PRIVATE_KEY_B64"
MAX_RDB = 16 * 1024 * 1024
FPR = re.compile(r"^[0-9A-F]{40}$")
COUNT_LUA = (
    "local function c(p) local n=0; local cur='0'; repeat "
    "local r=redis.call('SCAN',cur,'MATCH',p,'COUNT',1000); "
    "cur=r[1]; n=n+#r[2]; until cur=='0'; return n end; "
    "return c('gw:oauth:token:*')..'|'..c('gw:oauth:refresh:active:*')..'|'.."
    "c('gw:oauth:refresh:revoked:*')"
)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_recovery_key_from_env(path):
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
        matches = [line[len(RECOVERY_KEY_ENV) + 1:]
                   for line in lines if line.startswith(RECOVERY_KEY_ENV + "=")]
        require(len(matches) == 1, "recovery key setting missing or duplicated")
        return base64.b64decode(matches[0], validate=True)
    except (OSError, UnicodeError, ValueError):
        raise ValueError("unable to load local recovery key setting") from None


def import_recovery_home(env_file):
    key_data = read_recovery_key_from_env(env_file)
    root = Path(tempfile.mkdtemp(prefix="vps-m6-recovery.", dir="/dev/shm"))
    os.chmod(root, 0o700)
    home = root / "gnupg"
    home.mkdir(mode=0o700)
    os.chmod(home, 0o700)
    key_file = root / "private.asc"
    try:
        key_file.write_bytes(key_data)
        os.chmod(key_file, 0o600)
        subprocess.run(["gpg", "--homedir", str(home), "--batch", "--import",
                        str(key_file)], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, timeout=30, check=True)
    except Exception:
        shutil.rmtree(root, ignore_errors=True)
        raise ValueError("local recovery key import failed") from None
    finally:
        key_data = b""
        try:
            key_file.unlink()
        except FileNotFoundError:
            pass
    return root, home


def cleanup_recovery_home(root, home):
    if home is not None:
        try:
            subprocess.run(["gpgconf", "--homedir", str(home), "--kill", "gpg-agent"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=10, check=False)
        except Exception:
            pass
    if root is not None and root.parent == Path("/dev/shm") \
            and root.name.startswith("vps-m6-recovery."):
        shutil.rmtree(root, ignore_errors=True)


def verify_ciphertext(path):
    path = Path(path)
    require(not path.is_symlink() and path.is_file(), "ciphertext file unavailable")
    digest = hashlib.sha256()
    count = 0
    with path.open("rb") as source:
        while True:
            block = source.read(65536)
            if not block:
                break
            count += len(block)
            digest.update(block)
    require(count == EXPECTED_CIPHERTEXT_BYTES
            and digest.hexdigest() == EXPECTED_CIPHERTEXT_SHA256,
            "ciphertext integrity check failed")
    return path


def verify_recovery_home(home, runner=subprocess.run):
    home = Path(home)
    require(home.exists(), "temporary recovery home path is missing")
    require(not home.is_symlink(), "temporary recovery home must not be a symlink")
    require(home.is_dir(), "temporary recovery home is not a directory")
    info = home.stat()
    if os.name == "posix":
        require(info.st_mode & 0o077 == 0,
                "temporary recovery home permissions are too broad")
    result = runner(["gpg", "--homedir", str(home), "--batch", "--with-colons",
                     "--fingerprint", "--list-secret-keys"],
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    timeout=15, check=True)
    found = False
    for line in result.stdout.splitlines():
        if line.startswith(b"fpr:"):
            fields = line.decode("ascii", "ignore").split(":")
            if len(fields) > 9 and fields[9] == RECOVERY_FINGERPRINT:
                found = True
    require(found, "temporary home does not contain the pinned recovery key")
    return home


def parse_counts(raw):
    try:
        parts = raw.decode("ascii").strip().split("|")
        values = [int(part) for part in parts]
    except (UnicodeDecodeError, ValueError):
        raise ValueError("restored Redis aggregate response invalid") from None
    require(len(values) == 3 and all(v >= 0 for v in values),
            "restored Redis aggregate response invalid")
    access, active_refresh, revoked = values
    require(active_refresh == 0 and revoked >= 1,
            "restored OAuth revocation state did not match expected state")
    return {"access_tokens": access, "active_refresh_grants": active_refresh,
            "revoked_families": revoked}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ciphertext", required=True, type=Path)
    home_group = parser.add_mutually_exclusive_group(required=True)
    home_group.add_argument("--gnupg-home", type=Path,
                            help="existing temporary GPG home containing the pinned key")
    home_group.add_argument("--env-file", type=Path,
                            help="local vault env file; key is imported in RAM and never printed")
    parser.add_argument("--docker", default="/mnt/c/Program Files/Docker/Docker/resources/bin/docker.exe")
    args = parser.parse_args()
    phase = "preflight"
    name = "m8-oauth-redis-restore-" + secrets.token_hex(5)
    created = False
    recovery_root = recovery_home = None
    gpg = sink = None
    try:
        require(Path(args.docker).is_file(), "Docker Desktop CLI unavailable in WSL")
        ciphertext = verify_ciphertext(args.ciphertext)
        if args.env_file:
            phase = "key_import"
            recovery_root, recovery_home = import_recovery_home(args.env_file)
            home = recovery_home
        else:
            home = args.gnupg_home
        phase = "recovery_key_check"
        home = verify_recovery_home(home)
        print("Recovery key verified: " + RECOVERY_FINGERPRINT)
        subprocess.run([args.docker, "image", "inspect", IMAGE],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       timeout=30, check=True)
        phase = "isolated_container"
        subprocess.run([args.docker, "run", "--pull=never", "-d", "--name", name,
            "--label", "platform.m8=oauth-rdb-restore", "--network", "none",
            "--read-only", "--tmpfs", "/data:rw,nosuid,nodev,mode=0700,uid=999,gid=999,size=32m",
            "--memory", "128m", "--cpus", "0.25", "--entrypoint", "sh", IMAGE,
            "-c", "sleep 600"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=45, check=True)
        created = True
        phase = "decrypt_and_stream"
        gpg = subprocess.Popen(["gpg", "--homedir", str(home), "--batch", "--no-tty",
            "--quiet", "--decrypt", str(ciphertext)], stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL)
        sink = subprocess.Popen([args.docker, "exec", "-i", name, "sh", "-ec",
            "umask 077; cat > /data/dump.rdb"], stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        digest = hashlib.sha256()
        size = 0
        while True:
            block = gpg.stdout.read(65536)
            if not block:
                break
            size += len(block)
            require(size <= MAX_RDB, "restored RDB exceeds size bound")
            digest.update(block)
            sink.stdin.write(block)
        sink.stdin.close()
        sink.stdin = None
        gpg_code = gpg.wait(timeout=90)
        sink_code = sink.wait(timeout=30)
        require(gpg_code == 0 and sink_code == 0,
                "decryption or isolated RDB transfer failed")
        require(digest.hexdigest() == EXPECTED_RDB_SHA256,
                "decrypted RDB hash mismatch")
        phase = "redis_restore"
        subprocess.run([args.docker, "exec", "-d", name, "redis-server", "--bind",
            "127.0.0.1", "--port", "6379", "--dir", "/data", "--dbfilename",
            "dump.rdb", "--save", "", "--appendonly", "no", "--protected-mode",
            "yes", "--daemonize", "yes", "--pidfile", "/data/redis.pid"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20, check=True)
        counts = None
        for _ in range(30):
            ping = subprocess.run([args.docker, "exec", name, "redis-cli", "-h",
                "127.0.0.1", "ping"], stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL, timeout=10)
            if ping.returncode == 0 and ping.stdout.strip() == b"PONG":
                break
            time.sleep(1)
        else:
            raise ValueError("restored Redis did not become ready")
        aggregate = subprocess.run([args.docker, "exec", name, "redis-cli", "--raw",
            "-h", "127.0.0.1", "EVAL", COUNT_LUA, "0"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15, check=True).stdout
        counts = parse_counts(aggregate)
        print(json.dumps({"result": "PASS_M8_OAUTH_REDIS_ISOLATED_RESTORE",
            "rdb_bytes": size, "rdb_sha256": digest.hexdigest(), **counts,
            "container_network": "none", "plaintext_disk": False}, sort_keys=True))
        return 0
    except ValueError as exc:
        # Validation messages are fixed safe strings; include them so an
        # operator can diagnose preflight failures without exposing data.
        print("FAIL_M8_OAUTH_REDIS_RESTORE phase=" + phase + " reason=" + str(exc),
              file=sys.stderr)
        return 1
    except Exception as exc:
        print("FAIL_M8_OAUTH_REDIS_RESTORE phase=" + phase + " type=" + type(exc).__name__,
              file=sys.stderr)
        return 1
    finally:
        for process in (gpg, sink):
            if process is not None and process.poll() is None:
                process.kill()
                process.wait()
        if created:
            subprocess.run([args.docker, "rm", "-f", name], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=30, check=False)
        cleanup_recovery_home(recovery_root, recovery_home)


if __name__ == "__main__":
    raise SystemExit(main())
