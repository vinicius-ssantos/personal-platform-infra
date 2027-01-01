"""The VPS Secret template must satisfy every required secretKeyRef of the gateway."""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEPLOYMENT = ROOT / "k8s/base/apps/central-mcp-gateway/deployment.yaml"
TEMPLATE = ROOT / "k8s/overlays/vps/platform-secrets-vps.yaml.example"


def required_keys() -> set[str]:
    keys = set()
    for block in re.split(r"\n\s*- name: ", DEPLOYMENT.read_text(encoding="utf-8")):
        if "secretKeyRef:" in block and "optional: true" not in block:
            keys.add(re.search(r"\bkey: (\w+)", block).group(1))
    return keys


def template_keys() -> set[str]:
    for document in TEMPLATE.read_text(encoding="utf-8").split("\n---"):
        if re.search(r"^\s*namespace: mcp$", document, re.MULTILINE):
            return set(re.findall(r"^  (\w+):", document.split("stringData:")[1], re.MULTILINE))
    return set()


class GatewaySecretTemplate(unittest.TestCase):
    def test_required_keys_are_present(self) -> None:
        required = required_keys()
        self.assertIn("CENTRAL_MCP_GATEWAY_SESSION_SECRET", required)
        self.assertEqual(sorted(required - template_keys()), [])


if __name__ == "__main__":
    unittest.main()
