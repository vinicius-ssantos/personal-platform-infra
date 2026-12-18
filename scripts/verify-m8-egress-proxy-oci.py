#!/usr/bin/env python3
"""Validate a Buildx OCI archive and its SBOM/provenance digest chain."""
from __future__ import annotations

import argparse
import gzip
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


def archive_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_docker_archive(path: Path, config_digest: str, expected_config: bytes,
                          expected_tag: str | None) -> str:
    with tarfile.open(path, "r:") as docker_tar:
        members = {}
        for member in docker_tar.getmembers():
            name = PurePosixPath(member.name)
            require(not name.is_absolute() and ".." not in name.parts,
                    "Docker archive contains an unsafe member path")
            require(member.name not in members, "Docker archive contains duplicate paths")
            require(member.isfile() or member.isdir(),
                    "Docker archive contains a non-regular entry")
            members[member.name] = member

        manifest_member = members.get("manifest.json")
        require(manifest_member is not None and manifest_member.isfile(),
                "Docker archive manifest.json is missing")
        manifest_stream = docker_tar.extractfile(manifest_member)
        require(manifest_stream is not None, "Docker archive manifest cannot be read")
        docker_manifest = json.loads(manifest_stream.read())
        require(isinstance(docker_manifest, list) and len(docker_manifest) == 1,
                "expected exactly one image in Docker archive")
        image = docker_manifest[0]
        tags = image.get("RepoTags", [])
        if expected_tag:
            require(expected_tag in tags, "Docker archive image tag mismatch")

        config_path = image.get("Config", "")
        config_member = members.get(config_path)
        require(config_member is not None and config_member.isfile(),
                "Docker archive image config is missing")
        config_stream = docker_tar.extractfile(config_member)
        require(config_stream is not None, "Docker archive image config cannot be read")
        config_raw = config_stream.read(config_member.size + 1)
        require(len(config_raw) == config_member.size, "Docker archive image config is truncated")
        expected_config_hex = config_digest.removeprefix("sha256:")
        require(sha256(config_raw) == expected_config_hex and config_raw == expected_config,
                "Docker archive image config differs from the attested OCI manifest")
        docker_config = parse_json(config_raw, "Docker archive image config")
        diff_ids = docker_config.get("rootfs", {}).get("diff_ids", [])
        layers = image.get("Layers", [])
        require(isinstance(diff_ids, list) and len(diff_ids) == len(layers),
                "Docker archive layer list does not match config rootfs diff IDs")

        for layer_path, diff_id in zip(layers, diff_ids):
            layer_member = members.get(layer_path)
            require(layer_member is not None and layer_member.isfile(),
                    f"Docker archive layer is missing: {layer_path}")
            layer_stream = docker_tar.extractfile(layer_member)
            require(layer_stream is not None, f"Docker archive layer cannot be read: {layer_path}")
            prefix = layer_stream.read(2)
            layer_stream.seek(0)
            unpacked = gzip.GzipFile(fileobj=layer_stream) if prefix == b"\x1f\x8b" else layer_stream
            digest = hashlib.sha256()
            for chunk in iter(lambda: unpacked.read(1024 * 1024), b""):
                digest.update(chunk)
            require(diff_id == "sha256:" + digest.hexdigest(),
                    f"Docker archive layer rootfs digest mismatch: {layer_path}")

    return archive_sha256(path)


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


def verify(archive_path: Path, metadata_path: Path, expected_revision: str | None,
           docker_archive_path: Path | None, expected_docker_tag: str | None) -> dict:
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

    archive_hash = archive_sha256(archive_path)
    result = {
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
    if docker_archive_path:
        result["docker_archive_sha256"] = verify_docker_archive(
            docker_archive_path, config_desc.get("digest", ""), config_raw, expected_docker_tag)
        result["docker_archive_rootfs_matches_oci"] = True
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--expected-revision")
    parser.add_argument("--docker-archive", type=Path)
    parser.add_argument("--expected-docker-tag")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()
    try:
        result = verify(args.archive, args.metadata, args.expected_revision,
                        args.docker_archive, args.expected_docker_tag)
    except (InvalidArchive, OSError, tarfile.TarError, gzip.BadGzipFile,
            EOFError, KeyError, TypeError, AttributeError, json.JSONDecodeError) as exc:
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
