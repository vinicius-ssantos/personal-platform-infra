#!/usr/bin/env python3
"""Fetch and verify OCI evidence, then prepare unsigned M8 release statements.

Registry authentication is delegated to Docker's credential helper. This tool
never reads credentials directly and never signs. Outputs default to the
operator's local application data directory, outside the repository.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / (
    "PlatformVpsOperations/m8-signing/evidence"
)
SIGNER_SHA256 = "72b7fab0af2252c88f1719640e088014aa58a554e8c69df20d882a4671005f0e"
ARTIFACTS = (
    {
        "key": "gateway",
        "repository": "vinicius-ssantos/central-mcp-gateway",
        "source_commit": "bbb73af9be60e3ccb82953aae1de325fbe0a51d3",
        "workflow": ".github/workflows/release.yml",
        "index_sha256": "5fa796a78e5ddd06733718f3cdb883f5c685ca34a181686e776a575075e8d593",
        "manifest_sha256": "a12ced5d74cdb9e5090d83dce06e850decdd3e61a79f3f8e4404d4e4112c607c",
    },
    {
        "key": "github-unified-mcp",
        "repository": "vinicius-ssantos/github-unified-mcp",
        "source_commit": "72dbc348c57efeaa56117cbd4f2dca5817c915e3",
        "workflow": ".github/workflows/release.yml",
        "index_sha256": "271adae742b45c126e0033dba6616b88873f0202ec8113b119cd615dcaf8fadc",
        "manifest_sha256": "646a36ce3922de5ea10d97e26f9aee12076f160b39ebdde6aa4ef91661b6a3fb",
    },
    {
        "key": "repo-research-mcp",
        "repository": "vinicius-ssantos/repo-research-mcp",
        "source_commit": "1747f54d3b455788af596c9a02f425af37f12c38",
        "workflow": ".github/workflows/publish-ghcr.yml",
        "index_sha256": "440e65b9885e3855dee1403f03fad9fcb0915ac9a19b27c247faf126540c5793",
        "manifest_sha256": "1cd0841f1b67d38efa1fa61e7a4679d2e6fe035fca3bf88e79d05c61e14f22fc",
    },
)

GATEWAY_REFRESH = {
    "key": "gateway-v0.53.2",
    "repository": "vinicius-ssantos/central-mcp-gateway",
    "source_commit": "ed8eaac07935ea024b1235729c3c8539568192ec",
    "workflow": ".github/workflows/release.yml",
    "index_sha256": "3bfa76131527951c1a7505f414d8a6e374e22412c65517e1613a5387138dc29b",
    "manifest_sha256": "7ecd98f7cd6e92b26482a90338443e2e57cf919077baab92a40cb54577c2a3e1",
}

GATEWAY_V0540 = {
    "key": "gateway-v0.54.0",
    "repository": "vinicius-ssantos/central-mcp-gateway",
    "source_commit": "722f4ec28eaacbdce726a5a5724b9dd316883df2",
    "workflow": ".github/workflows/release.yml",
    "index_sha256": "1c92d268915898a01d617348fc0e7e0e967b53d84e1aed94eefc30042b9ba078",
    "manifest_sha256": "a5cb0ed8df1817f6cca00aec4c98ca42926f83d800db6ee557408f3a53539ba7",
}


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def run_bytes(*args: str) -> bytes:
    try:
        proc = subprocess.run(args, check=True, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=180)
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"command failed: {args[0]}") from exc
    return proc.stdout


def run_quiet(*args: str) -> None:
    try:
        subprocess.run(args, check=True, stdout=subprocess.DEVNULL,
                       stderr=subprocess.PIPE, timeout=180)
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"command failed: {args[0]}") from exc


def unique_pairs(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON object key")
        result[key] = value
    return result


def json_doc(raw: bytes, expected_sha: str, label: str) -> dict:
    if sha(raw) != expected_sha:
        raise ValueError(f"{label} digest mismatch")
    value = json.loads(raw, object_pairs_hook=unique_pairs)
    if not isinstance(value, dict):
        raise ValueError(f"{label} is not a JSON object")
    return value


def blob_from_archive(archive: Path, digest: str, expected_size: int) -> bytes:
    member_name = f"blobs/sha256/{digest}"
    with tarfile.open(archive, "r:") as bundle:
        try:
            member = bundle.getmember(member_name)
        except KeyError as exc:
            raise ValueError("expected OCI blob missing from Docker save archive") from exc
        if not member.isfile() or member.size != expected_size:
            raise ValueError("OCI blob type or size mismatch")
        stream = bundle.extractfile(member)
        if stream is None:
            raise ValueError("OCI blob could not be read")
        raw = stream.read(expected_size + 1)
    if len(raw) != expected_size or sha(raw) != digest:
        raise ValueError("OCI blob digest mismatch")
    return raw


def prepare(item: dict) -> tuple[Path, str]:
    repo = item["repository"].lower()
    image = f"ghcr.io/{repo}"
    index_raw = run_bytes("docker", "buildx", "imagetools", "inspect", "--raw",
                          f"{image}@sha256:{item['index_sha256']}")
    index = json_doc(index_raw, item["index_sha256"], "OCI index")
    if index.get("schemaVersion") != 2:
        raise ValueError("unexpected OCI index schema")
    descriptors = index.get("manifests", [])
    runtime = [d for d in descriptors if d.get("digest") ==
               "sha256:" + item["manifest_sha256"]]
    attestations = [d for d in descriptors if
                    d.get("annotations", {}).get("vnd.docker.reference.type") ==
                    "attestation-manifest" and
                    d.get("annotations", {}).get("vnd.docker.reference.digest") ==
                    "sha256:" + item["manifest_sha256"]]
    if len(runtime) != 1 or len(attestations) != 1:
        raise ValueError("expected one runtime manifest and one attached attestation")
    runtime_desc = runtime[0]
    if runtime_desc.get("platform", {}).get("os") != "linux" or \
            runtime_desc.get("platform", {}).get("architecture") != "amd64":
        raise ValueError("runtime descriptor platform mismatch")
    manifest_digest = item["manifest_sha256"]
    manifest_raw = run_bytes("docker", "buildx", "imagetools", "inspect", "--raw",
                              f"{image}@sha256:{manifest_digest}")
    manifest = json_doc(manifest_raw, manifest_digest, "runtime manifest")
    if manifest.get("schemaVersion") != 2:
        raise ValueError("unexpected runtime manifest schema")
    if len(manifest_raw) != runtime_desc.get("size"):
        raise ValueError("runtime descriptor size mismatch")

    att_desc = attestations[0]
    att_digest = att_desc["digest"].removeprefix("sha256:")
    att_size = att_desc["size"]
    output = OUTPUT / item["key"]
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="m8-oci-") as tmp:
        archive = Path(tmp) / "attestation.tar"
        att_ref = f"{image}@sha256:{att_digest}"
        run_quiet("docker", "pull", "--platform", "unknown/unknown", att_ref)
        run_quiet("docker", "image", "save", "-o", str(archive), att_ref)
        att_raw = blob_from_archive(archive, att_digest, att_size)
        att = json_doc(att_raw, att_digest, "attestation manifest")
        if att_desc.get("annotations", {}).get("vnd.docker.reference.type") != \
                "attestation-manifest" or att_desc.get("size") != len(att_raw) or \
                att_desc.get("annotations", {}).get("vnd.docker.reference.digest") != \
                "sha256:" + manifest_digest:
            raise ValueError("OCI attestation descriptor mismatch")

        evidence_raw = {}
        expected_types = {"https://spdx.dev/Document": "sbom",
                          "https://slsa.dev/provenance/v1": "provenance"}
        for layer in att.get("layers", []):
            predicate = layer.get("annotations", {}).get("in-toto.io/predicate-type")
            name = expected_types.get(predicate)
            if name is None or name in evidence_raw:
                continue
            if layer.get("mediaType") != "application/vnd.in-toto+json":
                raise ValueError("unexpected attestation layer media type")
            digest = layer.get("digest", "").removeprefix("sha256:")
            evidence_raw[name] = blob_from_archive(archive, digest, layer.get("size", -1))
            evidence_doc = json_doc(evidence_raw[name], digest, name)
            expected_predicate = ("https://spdx.dev/Document" if name == "sbom"
                                  else "https://slsa.dev/provenance/v1")
            if evidence_doc.get("predicateType") != expected_predicate or \
                    not any(subject.get("digest", {}).get("sha256") == manifest_digest
                            for subject in evidence_doc.get("subject", [])) or \
                    not isinstance(evidence_doc.get("predicate"), dict):
                raise ValueError(f"{name} subject or predicate mismatch")
        if set(evidence_raw) != {"sbom", "provenance"}:
            raise ValueError("attestation must include SPDX SBOM and SLSA provenance")

    # Preserve exact registry/OCI bytes used by the verifier.
    raw_files = {"index.json": index_raw, "manifest.json": manifest_raw,
                 "attestation.json": att_raw,
                 **{name + ".json": raw for name, raw in evidence_raw.items()}}
    for filename, raw in raw_files.items():
        (output / filename).write_bytes(raw)

    evidence_sha = {name: sha(raw_files[name + ".json"])
                    for name in ("attestation", "sbom", "provenance")}
    statement = {
        "_type": "https://in-toto.io/Statement/v1",
        "subject": [
            {"name": image, "digest": {"sha256": item["index_sha256"]}},
            {"name": image + "#linux/amd64", "digest": {"sha256": manifest_digest}},
        ],
        "predicateType": "https://personal-platform.invalid/attestations/mcp-release/v1",
        "predicate": {"repository": repo, "sourceCommit": item["source_commit"],
                       "workflow": item["workflow"], "platform": "linux/amd64",
                       "evidence": evidence_sha},
    }
    statement_raw = (json.dumps(statement, sort_keys=True, separators=(",", ":")) + "\n").encode()
    statement_path = output / "statement.json"
    statement_path.write_bytes(statement_raw)
    readme = output / "SIGNING-INSTRUCTIONS.txt"
    readme.write_text(
        "M8 release statement: review statement.json, then sign its exact SHA256.\n"
        f"Statement SHA256: {sha(statement_raw)}\n"
        f"Repository: {repo}\nSource commit: {item['source_commit']}\n"
        f"Trusted workflow: {item['workflow']}\nIndex: sha256:{item['index_sha256']}\n"
        f"linux/amd64 manifest: sha256:{manifest_digest}\n"
        f"Signer fingerprint: {SIGNER_SHA256}\n"
        "Private key remains non-exportable in Windows CurrentUser\\My.\n"
        "PowerShell signing command (writes only statement.sig here):\n"
        f"pwsh -NoProfile -File \"{ROOT / 'scripts/sign-vps-m8-release.ps1'}\" "
        f"-StatementPath \"{statement_path}\" -SignaturePath \"{output / 'statement.sig'}\" "
        "-CertificateThumbprint 514a83a173cedc89eb88c05ee969e1f69f646590 "
        f"-TrustedPublicKeySha256 {SIGNER_SHA256} "
        f"-ConfirmStatementSha256 {sha(statement_raw)}\n"
        "After signing, verify with scripts/verify-vps-m8-artifact-trust.py using the\n"
        "coordinates and evidence files in this directory. Do not commit this bundle.\n",
        encoding="utf-8",
    )
    return statement_path, sha(statement_raw)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--artifact",
        choices=[*(item["key"] for item in ARTIFACTS),
                 GATEWAY_REFRESH["key"], GATEWAY_V0540["key"]],
        help="prepare one artifact (default: the original three M8 artifacts)",
    )
    args = parser.parse_args()
    selected = (
        [GATEWAY_V0540] if args.artifact == GATEWAY_V0540["key"] else
        [GATEWAY_REFRESH] if args.artifact == GATEWAY_REFRESH["key"] else
        [item for item in ARTIFACTS if item["key"] == args.artifact] if args.artifact else
        list(ARTIFACTS)
    )
    try:
        results = [prepare(item) for item in selected]
    except (RuntimeError, ValueError, OSError, json.JSONDecodeError,
            tarfile.TarError, AttributeError, TypeError) as exc:
        print(f"M8_STATEMENTS=BLOCKED reason={exc}")
        return 1
    for item, (path, digest) in zip(selected, results):
        print(f"{item['key']} statement={path} sha256={digest}")
    print("M8_STATEMENTS=PREPARED_UNSIGNED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
