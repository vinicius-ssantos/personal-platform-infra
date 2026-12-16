#!/usr/bin/env python3
"""Qualify the pinned R2 SDK wheel set in a disposable Linux CI environment."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import urllib.request
import venv

PACKAGES = {
    "boto3": "1.45.0",
    "botocore": "1.45.0",
    "s3transfer": "0.19.4",
    "jmespath": "1.1.0",
    "urllib3": "2.8.1",
    "python-dateutil": "2.9.0.post0",
    "six": "1.17.0",
}


def json_request(url, data=None):
    request = urllib.request.Request(
        url, data=None if data is None else json.dumps(data).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "platform-m6-qualification"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def main():
    if sys.platform != "linux" or sys.version_info[:2] != (3, 12):
        raise SystemExit("Use a disposable Linux Python 3.12 environment")
    os.umask(0o077)
    committed_lock = Path(__file__).with_name("requirements-vps-m6-r2.lock").read_text(encoding="utf-8")
    pins = []
    for name, version in PACKAGES.items():
        data = json_request(f"https://pypi.org/pypi/{name}/{version}/json")
        wheels = [w for w in data["urls"] if w["filename"].endswith("none-any.whl")
                  and not w.get("yanked")]
        if data["info"]["version"] != version or len(wheels) != 1:
            raise SystemExit(f"Wheel qualification failed: {name}")
        wheel = wheels[0]
        if not wheel["url"].startswith("https://files.pythonhosted.org/"):
            raise SystemExit("Unexpected wheel origin")
        pins.append((name, version, wheel))
    queries = [{"package": {"name": n, "ecosystem": "PyPI"}, "version": v}
               for n, v in PACKAGES.items()]
    advisory = json_request("https://api.osv.dev/v1/querybatch", {"queries": queries})
    if len(advisory["results"]) != len(pins):
        raise SystemExit("Incomplete advisory response")
    for (name, version, _), result in zip(pins, advisory["results"]):
        vulns = [v["id"] for v in result.get("vulns", [])]
        print("OSV", name, version, json.dumps(vulns), flush=True)
        if vulns:
            raise SystemExit("Known vulnerability; resolve before promotion")
    with tempfile.TemporaryDirectory(prefix="m6-sdk-") as tmp:
        root = Path(tmp)
        wheels_dir = root / "wheels"
        wheels_dir.mkdir()
        lines = []
        for name, version, wheel in pins:
            expected = wheel["digests"]["sha256"]
            if len(expected) != 64 or wheel["size"] > 32 * 1024 * 1024:
                raise SystemExit("Invalid wheel metadata")
            with urllib.request.urlopen(wheel["url"], timeout=60) as response:
                data = response.read(wheel["size"] + 1)
            if len(data) != wheel["size"] or hashlib.sha256(data).hexdigest() != expected:
                raise SystemExit("Wheel hash or size mismatch")
            (wheels_dir / wheel["filename"]).write_bytes(data)
            lines.append(f"{name}=={version} --hash=sha256:{expected}")
        lock = root / "requirements.lock"
        lock.write_text("\n".join(lines) + "\n", encoding="utf-8")
        if lock.read_text() != committed_lock:
            raise SystemExit("Wheel hashes differ from reviewed lockfile")
        print("PASS_COMMITTED_LOCK_MATCH", flush=True)
        venv.EnvBuilder(with_pip=True).create(root / "venv")
        py = str(root / "venv/bin/python")
        env = {"PATH": "/usr/bin:/bin", "HOME": str(root), "AWS_EC2_METADATA_DISABLED": "true",
               "PIP_CONFIG_FILE": os.devnull}
        subprocess.run([py, "-m", "pip", "install", "--disable-pip-version-check",
                        "--no-index", "--find-links", str(wheels_dir), "--require-hashes",
                        "-r", str(lock)], env=env, check=True, timeout=120)
        subprocess.run([py, "-m", "pip", "check"], env=env, check=True, timeout=30)
        # No AWS credentials or network calls. Confirm the exact S3 service
        # model and serialized request contain the required conditional header.
        test = """
import boto3
from botocore.config import Config
from botocore.stub import Stubber
client = boto3.client("s3", region_name="auto", endpoint_url="https://example.invalid",
                      aws_access_key_id="fixture", aws_secret_access_key="fixture",
                      config=Config(signature_version="s3v4"))
op = client.meta.service_model.operation_model("PutObject")
assert "IfNoneMatch" in op.input_shape.members
params = {"Bucket": "fixture-bucket", "Key": "vps-m6/synthetic/fixture.gpg",
          "Body": b"fixture", "IfNoneMatch": "*"}
request = client._serializer.serialize_to_request(params, op)
assert request["headers"]["If-None-Match"] == "*"
with Stubber(client) as stub:
    stub.add_response("put_object", {}, params)
    client.put_object(**params)
print("PASS_SDK_MODEL_CONDITIONAL_PUT_AND_DEPENDENCIES")
"""
        subprocess.run([py, "-c", test], env=env, check=True, timeout=30)
    print("PASS_SDK_CANDIDATE_QUALIFICATION_NO_LIVE_R2_CALL")


if __name__ == "__main__":
    main()
