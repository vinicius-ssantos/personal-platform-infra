"""Offline guardrails for the isolated M8 Gateway runtime canary."""
import copy
import importlib.util
from pathlib import Path
import subprocess
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "gateway_canary", ROOT / "scripts/verify-vps-m8-gateway-canary.py")
canary = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(canary)


class GatewayCanaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rendered = subprocess.check_output(
            ["kubectl", "kustomize", str(ROOT / "k8s/overlays/m8-gateway-runtime-canary")],
            text=True,
        )
        cls.docs = [d for d in yaml.safe_load_all(rendered) if d]

    def setUp(self):
        self.data = copy.deepcopy(self.docs)

    def get(self, kind, name):
        return next(d for d in self.data if d["kind"] == kind
                    and d["metadata"]["name"] == name)

    def reject(self):
        with self.assertRaises(ValueError):
            canary.verify(self.data)

    def test_overlay_passes(self):
        canary.verify(self.data)

    def test_public_route_rejected(self):
        self.data.append({"kind": "Ingress", "metadata": {"name": "public", "namespace": "mcp"}})
        self.reject()

    def test_broad_public_ingress_rejected(self):
        policy = self.get("NetworkPolicy", "m8-gateway-canary-allow-cloudflared")
        policy["spec"]["ingress"][0]["from"].append({"namespaceSelector": {}})
        self.reject()

    def test_rolling_update_over_quota_rejected(self):
        deployment = self.get("Deployment", "m8-gateway-canary")
        deployment["spec"]["strategy"]["type"] = "RollingUpdate"
        self.reject()

    def test_mutable_image_rejected(self):
        c = self.get("Deployment", "m8-gateway-canary")["spec"]["template"]["spec"]["containers"][0]
        c["image"] = "central-mcp-gateway:latest"
        self.reject()

    def test_upstream_activation_rejected(self):
        self.get("ConfigMap", "m8-gateway-canary-config")["data"]["GATEWAY_UPSTREAM_LIFECYCLE"] = "github:required"
        self.reject()

    def test_write_tool_exposure_rejected(self):
        self.get("ConfigMap", "m8-gateway-canary-config")["data"]["GATEWAY_TOOL_ALLOWLIST"] += ",github.ruleset_upsert"
        self.reject()

    def test_public_egress_rejected(self):
        self.get("NetworkPolicy", "m8-gateway-canary-allow-redis")["spec"]["egress"].append(
            {"to": [{"ipBlock": {"cidr": "0.0.0.0/0"}}]})
        self.reject()

    def test_non_synthetic_secret_reference_rejected(self):
        c = self.get("Deployment", "m8-gateway-canary")["spec"]["template"]["spec"]["containers"][0]
        c["env"][0]["valueFrom"]["secretKeyRef"]["name"] = "platform-secrets"
        self.reject()


if __name__ == "__main__":
    unittest.main()
