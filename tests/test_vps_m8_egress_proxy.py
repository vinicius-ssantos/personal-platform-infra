"""Offline negative controls for the M8 egress-proxy canary."""
import copy
import importlib.util
from pathlib import Path
import subprocess
import unittest

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "egress_proxy", ROOT / "scripts/verify-vps-m8-egress-proxy.py")
egress = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(egress)


class EgressProxyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rendered = subprocess.check_output(
            ["kubectl", "kustomize", str(ROOT / "k8s/overlays/m8-wave1-egress-proxy")],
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
            egress.verify(self.data)

    def test_overlay_passes(self):
        egress.verify(self.data)

    def test_proxy_mutable_image(self):
        self.get("Deployment", "m8-egress-proxy")["spec"]["template"]["spec"]["containers"][0]["image"] = "ubuntu/squid:latest"
        self.reject()

    def test_proxy_clears_stale_pid_before_foreground_start(self):
        c = self.get("Deployment", "m8-egress-proxy")["spec"]["template"]["spec"]["containers"][0]
        self.assertEqual(c["command"], ["/bin/sh", "-c"])
        self.assertIn("rm -f /tmp/squid.pid && exec /usr/sbin/squid -N", c["args"][0])

    def test_proxy_public_service(self):
        self.get("Service", "m8-egress-proxy")["spec"]["type"] = "NodePort"
        self.reject()

    def test_existing_ingress_policy_must_target_only_clients(self):
        self.get("NetworkPolicy", "allow-platform-ingress")["spec"]["podSelector"] = {}
        self.reject()

    def test_existing_ingress_policy_must_limit_ports(self):
        self.get("NetworkPolicy", "allow-platform-ingress")["spec"]["ingress"][0]["ports"].append(
            {"protocol": "TCP", "port": 3128})
        self.reject()

    def test_squid_wildcard_host(self):
        cm = self.get("ConfigMap", "m8-egress-proxy-config")
        cm["data"]["squid.conf"] = cm["data"]["squid.conf"].replace(
            "api.github.com", ".")
        self.reject()

    def test_squid_allow_after_deny_all(self):
        cm = self.get("ConfigMap", "m8-egress-proxy-config")
        cm["data"]["squid.conf"] = cm["data"]["squid.conf"].replace(
            "http_access allow CONNECT allowed_github_api", "")
        self.reject()

    def test_squid_non_tls_port(self):
        cm = self.get("ConfigMap", "m8-egress-proxy-config")
        cm["data"]["squid.conf"] = cm["data"]["squid.conf"].replace(
            "acl SSL_ports port 443", "acl SSL_ports port 443 80")
        self.reject()

    def test_proxy_egress_unrestricted_port(self):
        policy = self.get("NetworkPolicy", "m8-egress-proxy-allow-github-api")
        policy["spec"]["egress"][-1]["ports"][0]["port"] = 53
        self.reject()

    def test_proxy_egress_private_range(self):
        policy = self.get("NetworkPolicy", "m8-egress-proxy-allow-github-api")
        policy["spec"]["egress"][-1]["to"][0]["ipBlock"]["except"].remove("169.254.0.0/16")
        self.reject()

    def test_client_bypasses_proxy_env(self):
        env = self.get("Deployment", "github-unified-mcp")["spec"]["template"]["spec"]["containers"][0]["env"]
        next(e for e in env if e["name"] == "HTTPS_PROXY")["value"] = ""
        self.reject()

    def test_client_direct_egress(self):
        policy = self.get("NetworkPolicy", "m8-egress-client-allow-only-proxy")
        policy["spec"]["egress"].append({"to": [{"ipBlock": {"cidr": "0.0.0.0/0"}}]})
        self.reject()

    def test_missing_private_resource(self):
        self.data.remove(self.get("NetworkPolicy", "m8-egress-proxy-ingress"))
        self.reject()

    def test_extra_public_route(self):
        self.data.append({"kind": "Ingress", "metadata": {"name": "public", "namespace": "mcp"}})
        self.reject()


if __name__ == "__main__":
    unittest.main()
