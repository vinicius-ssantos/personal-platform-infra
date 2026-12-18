#!/usr/bin/env python3
"""Validate a Buildx OCI archive and its SBOM/provenance digest chain."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import sys
import tarfile


SBOM_TYPE = "https://spdx.dev/Document"
PROVENANCE_TYPE = "https://slsa.dev/provenance/v1"
SCANNER_DIGEST = "a190379321cf51fba8c284a1834555b55e7bf58d577d574db23370461defc430"
BASE_DIGEST = "a8417def3fc37c2d8cf513fe69ef871d415a45a27847779fae461c5047710edd"
HEX = re.compile(r"^[0-9a-f]{64}$")


class InvalidArchive(ValueError):
    pass


def require(condition: bool, message: str) -> None:
    if not condition:
        raise InvalidArchive(message)


def parse_json(raw: bytes, label: str) -> dict:
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise InvalidArchive(f"{label} is not valid JSON") from exc
    require(isinstance(value, dict), f"{label} must be an object")
    return value


def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class OciArchive:
    def __init__(self, path: Path):
        self.tar = tarfile.open(path, "r:")
        self.members = {}
        for member in self.tar.getmembers():
            name = PurePosixPath(member.name)
            require(not name.is_absolute() and ".." not in name.parts,
                    "archive contains an unsafe member path")
            require(member.name not in self.members, "archive contains duplicate paths")
            require(member.isfile() or member.isdir(), "archive contains a non-regular entry")
            self.members[member.name] = member

    def read(self, name: str, expected_size: int | None = None) -> bytes:
        member = self.members.get(name)
        require(member is not None and member.isfile(), f"missing regular archive member: {name}")
        if expected_size is not None:
            require(member.size == expected_size, f"size mismatch for archive member: {name}")
        stream = self.tar.extractfile(member)
        require(stream is not None, f"cannot read archive member: {name}")
        raw = stream.read(member.size + 1)
        require(len(raw) == member.size, f"truncated archive member: {name}")
        return raw

    def blob(self, descriptor: dict) -> bytes:
        digest = descriptor.get("digest", "")
        require(isinstance(digest, str) and digest.startswith("sha256:"),
                "unsupported OCI descriptor digest")
        value = digest.removeprefix("sha256:")
        require(bool(HEX.fullmatch(value)), "invalid SHA256 in OCI descriptor")
        raw = self.read(f"blobs/sha256/{value}", descriptor.get("size"))
        require(sha256(raw) == value, f"digest mismatch for OCI blob {value}")
        return raw


def verify(archive_path: Path, metadata_path: Path, expected_revision: str | None) -> dict:
    metadata = parse_json(metadata_path.read_bytes(), "Buildx metadata")
    provenance_meta = metadata.get("buildx.build.provenance", {})
    require(isinstance(provenance_meta, dict), "Buildx provenance metadata missing")
    invocation = provenance_meta.get("invocation", {}).get("parameters", {}).get("root", {})
    request = invocation.get("request", {}).get("args", {})
    revision = request.get("vcs:revision")
    require(isinstance(revision, str) and bool(re.fullmatch(r"[0-9a-f]{40}", revision)),
            "source revision missing from Buildx provenance")
    if expected_revision:
        require(revision == expected_revision, "source revision does not match expected revision")
    context_path = request.get("vcs:localdir:context", "").replace("\\", "/")
    require(context_path.endswith("images/m8-egress-proxy"),
            "Buildx provenance context is not images/m8-egress-proxy")

    materials = provenance_meta.get("materials", [])
    material_digests = {m.get("digest", {}).get("sha256") for m in materials}
    require(SCANNER_DIGEST in material_digests, "pinned SBOM scanner is not recorded as a material")
    require(BASE_DIGEST in material_digests, "pinned Ubuntu base is not recorded as a material")

    container_digest = metadata.get("containerimage.digest", "")
    require(isinstance(container_digest, str) and container_digest.startswith("sha256:"),
            "Buildx container image digest missing")

    bundle = OciArchive(archive_path)
    root_index = parse_json(bundle.read("index.json"), "OCI root index")
    top_descriptors = root_index.get("manifests", [])
    top = [d for d in top_descriptors if d.get("digest") == container_digest]
    require(len(top) == 1, "Buildx digest is not uniquely bound by OCI root index")
    outer_raw = bundle.blob(top[0])
    outer = parse_json(outer_raw, "OCI image index")
    descriptors = outer.get("manifests", [])

    runtime = [d for d in descriptors if d.get("platform", {}).get("os") == "linux"
               and d.get("platform", {}).get("architecture") == "amd64"]
    require(len(runtime) == 1, "expected exactly one linux/amd64 runtime manifest")
    runtime_desc = runtime[0]
    runtime_digest = runtime_desc["digest"]
    runtime_manifest = parse_json(bundle.blob(runtime_desc), "runtime manifest")
    config_desc = runtime_manifest.get("config", {})
    config_raw = bundle.blob(config_desc)
    for layer in runtime_manifest.get("layers", []):
        bundle.blob(layer)

    attached = [d for d in descriptors
                if d.get("annotations", {}).get("vnd.docker.reference.type") == "attestation-manifest"
                and d.get("annotations", {}).get("vnd.docker.reference.digest") == runtime_digest]
    require(len(attached) == 1, "expected one attestation manifest attached to runtime digest")
    attestation = parse_json(bundle.blob(attached[0]), "attestation manifest")
    predicates = {}
    for layer in attestation.get("layers", []):
        predicate_type = layer.get("annotations", {}).get("in-toto.io/predicate-type")
        if predicate_type in (SBOM_TYPE, PROVENANCE_TYPE):
            require(predicate_type not in predicates, "duplicate SBOM/provenance statement")
            statement = parse_json(bundle.blob(layer), predicate_type)
            require(statement.get("predicateType") == predicate_type,
                    "attestation layer predicate type mismatch")
            subject_match = any(s.get("digest", {}).get("sha256") ==
                                runtime_digest.removeprefix("sha256:")
                                for s in statement.get("subject", []))
            require(subject_match, "attestation statement subject does not match runtime manifest")
            predicates[predicate_type] = statement
    require(set(predicates) == {SBOM_TYPE, PROVENANCE_TYPE},
            "OCI archive must include SPDX SBOM and SLSA provenance statements")

    archive_hash = hashlib.sha256(archive_path.read_bytes()).hexdigest()
    return {
        "source_revision": revision,
        "oci_archive_sha256": archive_hash,
        "oci_index_digest": container_digest,
        "linux_amd64_manifest_digest": runtime_digest,
        "config_digest": config_desc.get("digest"),
        "sbom_statement_digest": "sha256:" + sha256(bundle.blob(next(
            l for l in attestation["layers"]
            if l.get("annotations", {}).get("in-toto.io/predicate-type") == SBOM_TYPE))),
        "slsa_provenance_statement_digest": "sha256:" + sha256(bundle.blob(next(
            l for l in attestation["layers"]
            if l.get("annotations", {}).get("in-toto.io/predicate-type") == PROVENANCE_TYPE))),
        "buildx_builder_id": provenance_meta.get("builder", {}).get("id", ""),
        "verified": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--expected-revision")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.archive, args.metadata, args.expected_revision)
    except (InvalidArchive, OSError, tarfile.TarError, KeyError, TypeError, AttributeError) as exc:
        print(f"M8_EGRESS_PROXY_OCI=FAIL reason={exc}", file=sys.stderr)
        return 1
    rendered = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if args.json_out:
        args.json_out.write_text(rendered, encoding="utf-8")
    print("M8_EGRESS_PROXY_OCI=PASS_LOCAL_INTEGRITY")
    print(rendered, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
