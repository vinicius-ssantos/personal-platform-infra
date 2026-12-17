#!/usr/bin/env python3
"""Verify a private, detached release statement against pinned OCI evidence.

The public key and expected release coordinates MUST originate from independent
operator-controlled policy, not from the candidate bundle. No network or signing.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

TYPE = "https://in-toto.io/Statement/v1"
PREDICATE = "https://personal-platform.invalid/attestations/mcp-release/v1"
SLSA = "https://slsa.dev/provenance/v1"
SPDX = "https://spdx.dev/Document"
ED25519_SPKI = bytes.fromhex("302a300506032b6570032100")
ECDSA_P256_SPKI = bytes.fromhex(
    "3059301306072a8648ce3d020106082a8648ce3d03010703420004"
)
MAX_JSON = 32 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def bounded(path, limit=MAX_JSON):
    with Path(path).open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, "evidence too large")
    return data


def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "duplicate JSON key")
        result[key] = value
    return result


def document(raw):
    value = json.loads(raw, object_pairs_hook=unique)
    require(isinstance(value, dict), "expected JSON object")
    return value


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def openssl(args):
    try:
        proc = subprocess.run(
            ["openssl", *args], capture_output=True, check=False, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError("OpenSSL unavailable") from exc
    require(proc.returncode == 0, "cryptographic verification failed")
    return proc.stdout


def verify_signature(raw, signature, key, expected_fingerprint, algorithm):
    require(algorithm in {"ed25519", "ecdsa-p256"}, "unsupported signing algorithm")
    if algorithm == "ed25519":
        require(len(signature) == 64, "expected detached Ed25519 signature")
    else:
        require(8 <= len(signature) <= 72, "expected detached ECDSA-P256 signature")
    # Verify only copies of bytes already checked, avoiding a path substitution
    # between the fingerprint check and signature validation.
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / "key.pem").write_bytes(key)
        (d / "statement.json").write_bytes(raw)
        (d / "signature").write_bytes(signature)
        der = openssl(["pkey", "-pubin", "-in", str(d / "key.pem"), "-outform", "DER"])
        if algorithm == "ed25519":
            require(len(der) == 44 and der.startswith(ED25519_SPKI),
                    "expected Ed25519 public key")
        else:
            require(len(der) == 91 and der.startswith(ECDSA_P256_SPKI),
                    "expected ECDSA P-256 public key")
        require(sha(der) == expected_fingerprint, "untrusted signing key")
        if algorithm == "ed25519":
            openssl(["pkeyutl", "-verify", "-pubin", "-inkey", str(d / "key.pem"),
                     "-rawin", "-in", str(d / "statement.json"),
                     "-sigfile", str(d / "signature")])
        else:
            openssl(["dgst", "-sha256", "-verify", str(d / "key.pem"),
                     "-signature", str(d / "signature"), str(d / "statement.json")])


def descriptor(items, digest, message):
    matches = [item for item in items if item.get("digest") == "sha256:" + digest]
    require(len(matches) == 1, message)
    return matches[0]


def verify(args):
    require(bool(re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", args.repository)),
            "invalid repository")
    require(bool(re.fullmatch(r"[0-9a-f]{40}", args.source_sha)), "invalid source SHA")
    for value in (args.index_sha, args.signer_sha256):
        require(bool(re.fullmatch(r"[0-9a-f]{64}", value)), "invalid SHA256 policy")
    require(args.workflow.startswith(".github/workflows/") and args.workflow.endswith(".yml"),
            "invalid trusted workflow")
    statement = bounded(args.statement, 65536)
    verify_signature(statement, bounded(args.signature, 128),
                     bounded(args.public_key, 4096), args.signer_sha256,
                     args.signer_algorithm)
    stmt = document(statement)
    raw = {name: bounded(getattr(args, name)) for name in
           ("index", "manifest", "attestation", "sbom", "provenance")}
    digests = {name: sha(data) for name, data in raw.items()}
    require(digests["index"] == args.index_sha, "unexpected index digest")
    image = "ghcr.io/" + args.repository.lower()
    require(set(stmt) == {"_type", "subject", "predicateType", "predicate"}
            and stmt["_type"] == TYPE and stmt["predicateType"] == PREDICATE,
            "unexpected statement type")
    require(stmt["subject"] == [
        {"name": image, "digest": {"sha256": digests["index"]}},
        {"name": image + "#linux/amd64", "digest": {"sha256": digests["manifest"]}},
    ], "statement subject mismatch")
    require(stmt["predicate"] == {
        "repository": args.repository,
        "sourceCommit": args.source_sha,
        "workflow": args.workflow,
        "platform": "linux/amd64",
        "evidence": {k: digests[k] for k in ("attestation", "sbom", "provenance")},
    }, "signed release policy mismatch")
    index = document(raw["index"])
    require(index.get("schemaVersion") == 2, "unexpected OCI index")
    manifest = document(raw["manifest"])
    require(manifest.get("schemaVersion") == 2, "unexpected runtime manifest")
    desc = descriptor(index.get("manifests", []), digests["manifest"], "runtime absent from index")
    require(desc.get("platform", {}).get("os") == "linux"
            and desc.get("platform", {}).get("architecture") == "amd64"
            and desc.get("size") == len(raw["manifest"]), "unexpected runtime descriptor")
    att = descriptor(index.get("manifests", []), digests["attestation"], "attestation absent from index")
    annotations = att.get("annotations", {})
    require(att.get("size") == len(raw["attestation"])
            and annotations.get("vnd.docker.reference.type") == "attestation-manifest"
            and annotations.get("vnd.docker.reference.digest") == "sha256:" + digests["manifest"],
            "attestation subject mismatch")
    layers = document(raw["attestation"]).get("layers", [])
    for name, predicate in (("sbom", SPDX), ("provenance", SLSA)):
        layer = descriptor(layers, digests[name], "attested evidence absent")
        require(layer.get("size") == len(raw[name])
                and layer.get("annotations", {}).get("in-toto.io/predicate-type") == predicate,
                "unexpected attested predicate")
        evidence = document(raw[name])
        require(evidence.get("predicateType") == predicate, "predicate body mismatch")
        require(any(subject.get("digest", {}).get("sha256") == digests["manifest"]
                    for subject in evidence.get("subject", [])), "evidence subject mismatch")
        require(isinstance(evidence.get("predicate"), dict), "missing evidence predicate")
    return {"verified": True, "repository": args.repository, "source_commit": args.source_sha,
            "index_sha256": digests["index"], "manifest_sha256": digests["manifest"],
            "signer_sha256": args.signer_sha256, "signer_algorithm": args.signer_algorithm}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--signer-algorithm", choices=("ed25519", "ecdsa-p256"),
                        default="ed25519")
    for name in ("repository", "source-sha", "index-sha", "workflow", "signer-sha256",
                 "statement", "signature", "public-key", "index", "manifest",
                 "attestation", "sbom", "provenance"):
        parser.add_argument("--" + name, required=True)
    try:
        print(json.dumps(verify(parser.parse_args()), sort_keys=True))
    except (ValueError, OSError, TypeError, KeyError, AttributeError) as exc:
        parser.exit(1, "verification denied: " + str(exc) + "\n")


if __name__ == "__main__":
    main()
