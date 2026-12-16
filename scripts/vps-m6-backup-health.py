#!/usr/bin/env python3
"""Read-only, fail-closed health probe for recurring M6 backup journal."""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
import math
from pathlib import Path
import re
import sys

_spec = importlib.util.spec_from_file_location(
    "cycle", Path(__file__).with_name("vps-m6-backup-cycle.py"))
cycle = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cycle)
# Alert before the 24h RPO target, allowing for capture duration and recovery.
WARN_AGE = 18 * 3600
CRITICAL_AGE = 23 * 3600


def assess_asset(asset, entry, now):
    if not isinstance(entry, dict) or not entry:
        return "missing"
    status = entry.get("status")
    if status in ("capturing", "pending_upload"):
        attempts = entry.get("attempts")
        if type(attempts) is not int or not 0 <= attempts <= cycle.MAX_ATTEMPTS:
            return "invalid"
        if attempts >= cycle.MAX_ATTEMPTS:
            return "blocked"
        return "failed" if entry.get("error") else "pending"
    if status != "verified":
        return "invalid"
    file = entry.get("file")
    if not isinstance(file, str):
        return "invalid"
    match = re.fullmatch(asset + r"-(\d{8}T\d{6}Z)-[0-9a-f]{32}\.tar\.gpg", file)
    if not match:
        return "invalid"
    try:
        published = datetime.strptime(match[1], "%Y%m%dT%H%M%SZ").replace(
            tzinfo=timezone.utc).timestamp()
    except ValueError:
        return "invalid"
    verified = entry.get("verified_at")
    if (type(verified) not in (int, float) or not math.isfinite(verified)
            or not published <= verified <= now):
        return "invalid"
    digest = entry.get("sha256")
    evidence = entry.get("evidence")
    if (not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
            or not isinstance(evidence, dict)
            or evidence.get("object") != "vps-m6/recovery/" + asset + "/" + file
            or evidence.get("sha256") != digest
            or type(evidence.get("bytes")) is not int
            or not 0 < evidence["bytes"] <= cycle.common.MAX_CIPHERTEXT):
        return "invalid"
    age = now - published
    if age >= CRITICAL_AGE:
        return "stale"
    if age >= WARN_AGE:
        return "aging"
    return "healthy"


def assess(state, now):
    if not math.isfinite(now):
        raise ValueError("invalid clock")
    assets = state["assets"]
    if set(assets) - set(cycle.ASSETS):
        raise ValueError("unknown assets")
    return {asset: assess_asset(asset, assets.get(asset), now) for asset in cycle.ASSETS}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journal-dir", required=True, type=Path)
    args = parser.parse_args()
    try:
        directory = cycle.common.private_dir(args.journal_dir)
        results = assess(cycle.read_state(directory / "cycle.json"), cycle.utc())
    except Exception:
        # Never print internal paths, object names, hashes or exception text.
        results = {asset: "journal_invalid" for asset in cycle.ASSETS}
    healthy = all(value == "healthy" for value in results.values())
    print(json.dumps({"result": "backup_health", "healthy": healthy, "assets": results},
                     sort_keys=True))
    return 0 if healthy else 1


if __name__ == "__main__":
    sys.exit(main())
