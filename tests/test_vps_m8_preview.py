"""Negative controls against the rendered inert M8 preview (no cluster access)."""
import copy
import importlib.util
from pathlib import Path
import subprocess
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("preview", ROOT / "scripts/verify-vps-m8-preview.py")
preview = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(preview)


class PreviewTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rendered = subprocess.check_output(
            ["kubectl", "kustomize", str(ROOT / "k8s/overlays/m8-wave1-preview")],
            text=True,
        )
        cls.docs = [d for d in yaml.safe_load_all(rendered) if d]

    def setUp(self):
        self.data = copy.deepcopy(self.docs)

    def get(self, kind, name=None):
        return next(d for d in self.data if d["kind"] == kind
                    and (name is None or d["metadata"]["name"] == name))

    def reject(self):
        with self.assertRaises(ValueError):
            preview.verify(self.data)

    def test_preview(self):
        preview.verify(self.data)

    def test_replica(self):
        self.get("Deployment")["spec"]["replicas"] = 1
        self.reject()

    def test_ingress(self):
        self.data.append({"kind": "Ingress", "metadata": {"name": "public", "namespace": preview.NS}})
        self.reject()

    def test_mutable_image(self):
        self.get("Deployment")["spec"]["template"]["spec"]["containers"][0]["image"] = "example:main"
        self.reject()

    def test_wrong_namespace(self):
        self.get("Service")["metadata"]["namespace"] = "mcp"
        self.reject()

    def test_egress(self):
        self.get("NetworkPolicy")["spec"]["egress"] = [{}]
        self.reject()

    def test_nodeport(self):
        self.get("Service")["spec"]["type"] = "NodePort"
        self.reject()

    def test_write_enabled(self):
        self.get("ConfigMap")["data"]["GITHUB_READ_ONLY"] = "false"
        self.reject()

    def test_shared_secret(self):
        env = self.get("Deployment", "github-unified-mcp")["spec"]["template"]["spec"]["containers"][0]["env"]
        env[0]["valueFrom"]["secretKeyRef"]["name"] = "platform-secrets"
        self.reject()

    def test_extra_resource(self):
        self.data.append(copy.deepcopy(self.get("Service")))
        self.reject()

    def test_missing_resource(self):
        self.data.remove(self.get("NetworkPolicy"))
        self.reject()

    def test_non_numeric_identity(self):
        self.get("Deployment")["spec"]["template"]["spec"]["securityContext"].pop("runAsUser")
        self.reject()

    def test_sidecar_legacy_command(self):
        c = self.get("Deployment", "repo-research-sidecar")["spec"]["template"]["spec"]["containers"][0]
        c["command"] = ["python", "-c", "legacy_direct_mcp_run"]
        self.reject()

    def test_sidecar_host_wildcard(self):
        c = self.get("Deployment", "repo-research-sidecar")["spec"]["template"]["spec"]["containers"][0]
        next(e for e in c["env"] if e["name"] == "FASTMCP_ALLOWED_HOSTS")["value"] = "*"
        self.reject()

    def test_other_pinned_digest(self):
        c = self.get("Deployment", "github-unified-mcp")["spec"]["template"]["spec"]["containers"][0]
        c["image"] = "ghcr.io/vinicius-ssantos/github-unified-mcp@sha256:" + "a" * 64
        self.reject()

    def test_writable_rootfs(self):
        c = self.get("Deployment")["spec"]["template"]["spec"]["containers"][0]
        c["securityContext"]["readOnlyRootFilesystem"] = False
        self.reject()

    def test_host_volume(self):
        self.get("Deployment")["spec"]["template"]["spec"]["volumes"] = [
            {"name": "runtime-tmp", "hostPath": {"path": "/tmp"}}
        ]
        self.reject()

    def test_unbounded_tmp(self):
        self.get("Deployment")["spec"]["template"]["spec"]["volumes"][0]["emptyDir"].pop("sizeLimit")
        self.reject()

    def test_resource_increase(self):
        c = self.get("Deployment")["spec"]["template"]["spec"]["containers"][0]
        c["resources"]["limits"]["cpu"] = "1"
        self.reject()

    def test_interactive_tty(self):
        self.get("Deployment")["spec"]["template"]["spec"]["containers"][0]["tty"] = True
        self.reject()

    def test_github_host_wildcard(self):
        self.get("ConfigMap")["data"]["FASTMCP_ALLOWED_HOSTS"] = "*"
        self.reject()

    def test_host_network(self):
        self.get("Deployment")["spec"]["template"]["spec"]["hostNetwork"] = True
        self.reject()


if __name__ == "__main__":
    unittest.main()
