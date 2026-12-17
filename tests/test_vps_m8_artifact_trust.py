"""Disposable Ed25519 fixtures; never use production signing material."""
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest

spec = importlib.util.spec_from_file_location(
    "artifact_trust", Path(__file__).resolve().parents[1] / "scripts/verify-vps-m8-artifact-trust.py"
)
trust = importlib.util.module_from_spec(spec)
spec.loader.exec_module(trust)


class ArtifactTrustTests(unittest.TestCase):
    def setUp(self):
        if not shutil.which("openssl"):
            self.fail("OpenSSL required for M8 cryptographic gate")
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.args = SimpleNamespace(repository="fixture/project", source_sha="a" * 40,
                                    workflow=".github/workflows/release.yml",
                                    signer_algorithm="ed25519")
        self.private = self.root / "fixture-private.pem"
        self.args.public_key = self.root / "fixture-public.pem"
        self.args.signature = self.root / "signature"
        self.command("genpkey", "-algorithm", "ED25519", "-out", self.private)
        self.command("pkey", "-in", self.private, "-pubout", "-out", self.args.public_key)
        self.args.signer_sha256 = trust.sha(self.command("pkey", "-pubin", "-in",
                                                        self.args.public_key, "-outform", "DER"))
        self.rebuild()

    def command(self, *args):
        return subprocess.run(["openssl", *map(str, args)], capture_output=True,
                              check=True, timeout=10).stdout

    def write(self, name, body):
        path = self.root / (name + ".json")
        raw = json.dumps(body, separators=(",", ":"), sort_keys=True).encode()
        path.write_bytes(raw)
        setattr(self.args, name, path)
        return {"digest": "sha256:" + trust.sha(raw), "size": len(raw)}

    def rebuild(self, bad_platform=False, wrong_ref=False, wrong_predicate=False,
                wrong_evidence_subject=False, missing_layer=False):
        runtime = self.write("manifest", {"schemaVersion": 2, "layers": []})
        digest = runtime["digest"][7:]
        subjects = [{"name": "fixture", "digest": {"sha256":
                    "f" * 64 if wrong_evidence_subject else digest}}]
        sbom = self.write("sbom", {"_type": trust.TYPE, "predicateType": trust.SPDX,
                                   "subject": subjects, "predicate": {"spdxVersion": "SPDX-2.3"}})
        prov = self.write("provenance", {"_type": trust.TYPE, "predicateType": trust.SLSA,
                                         "subject": subjects, "predicate": {"buildDefinition": {}}})
        sbom["annotations"] = {"in-toto.io/predicate-type": trust.SPDX}
        prov["annotations"] = {"in-toto.io/predicate-type":
                                trust.SPDX if wrong_predicate else trust.SLSA}
        att = self.write("attestation", {"schemaVersion": 2,
                                         "layers": [sbom] if missing_layer else [sbom, prov]})
        runtime["platform"] = {"os": "linux", "architecture": "arm64" if bad_platform else "amd64"}
        att["annotations"] = {"vnd.docker.reference.type": "attestation-manifest",
                              "vnd.docker.reference.digest":
                              "sha256:" + "f" * 64 if wrong_ref else runtime["digest"]}
        index = self.write("index", {"schemaVersion": 2, "manifests": [runtime, att]})
        self.args.index_sha = index["digest"][7:]
        self.statement = {
            "_type": trust.TYPE, "predicateType": trust.PREDICATE,
            "subject": [{"name": "ghcr.io/fixture/project",
                         "digest": {"sha256": self.args.index_sha}},
                        {"name": "ghcr.io/fixture/project#linux/amd64",
                         "digest": {"sha256": digest}}],
            "predicate": {"repository": self.args.repository, "sourceCommit": self.args.source_sha,
                          "workflow": self.args.workflow, "platform": "linux/amd64",
                          "evidence": {"attestation": att["digest"][7:],
                                       "sbom": sbom["digest"][7:], "provenance": prov["digest"][7:]}},
        }
        self.sign()

    def sign(self):
        self.write("statement", self.statement)
        self.command("pkeyutl", "-sign", "-inkey", self.private, "-rawin",
                     "-in", self.args.statement, "-out", self.args.signature)

    def deny(self):
        with self.assertRaises(ValueError):
            trust.verify(self.args)

    def test_valid_signed_evidence(self):
        self.assertTrue(trust.verify(self.args)["verified"])

    def test_valid_ecdsa_p256_signed_evidence(self):
        private = self.root / "fixture-ecdsa-private.pem"
        public = self.root / "fixture-ecdsa-public.pem"
        self.command("genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:P-256",
                     "-out", private)
        self.command("pkey", "-in", private, "-pubout", "-out", public)
        self.args.public_key = public
        self.args.signer_algorithm = "ecdsa-p256"
        der = self.command("pkey", "-pubin", "-in", public, "-outform", "DER")
        self.args.signer_sha256 = trust.sha(der)
        self.command("dgst", "-sha256", "-sign", private, "-out", self.args.signature,
                     self.args.statement)
        result = trust.verify(self.args)
        self.assertTrue(result["verified"])
        self.assertEqual(result["signer_algorithm"], "ecdsa-p256")

    def test_ed25519_key_is_rejected_when_policy_selects_ecdsa(self):
        self.args.signer_algorithm = "ecdsa-p256"
        self.deny()

    def test_mutated_signature(self):
        raw = self.args.signature.read_bytes()
        self.args.signature.write_bytes(bytes([raw[0] ^ 1]) + raw[1:])
        self.deny()

    def test_mutated_statement(self):
        self.args.statement.write_bytes(self.args.statement.read_bytes() + b" ")
        self.deny()

    def test_untrusted_key(self):
        self.args.signer_sha256 = "f" * 64
        self.deny()

    def test_wrong_commit(self):
        self.args.source_sha = "b" * 40
        self.deny()

    def test_wrong_repo(self):
        self.args.repository = "fixture/other"
        self.deny()

    def test_wrong_workflow(self):
        self.args.workflow = ".github/workflows/other.yml"
        self.deny()

    def test_wrong_index(self):
        self.args.index_sha = "b" * 64
        self.deny()

    def test_wrong_platform_even_when_signed(self):
        self.rebuild(bad_platform=True)
        self.deny()

    def test_wrong_attestation_subject_even_when_signed(self):
        self.rebuild(wrong_ref=True)
        self.deny()

    def test_wrong_predicate_even_when_signed(self):
        self.rebuild(wrong_predicate=True)
        self.deny()

    def test_wrong_evidence_subject_even_when_signed(self):
        self.rebuild(wrong_evidence_subject=True)
        self.deny()

    def test_missing_provenance_even_when_signed(self):
        self.rebuild(missing_layer=True)
        self.deny()

    def test_mutated_sbom(self):
        self.args.sbom.write_bytes(self.args.sbom.read_bytes() + b" ")
        self.deny()

    def test_duplicate_json_key(self):
        with self.assertRaises(ValueError):
            trust.document(b'{"a":1,"a":2}')


if __name__ == "__main__":
    unittest.main()
