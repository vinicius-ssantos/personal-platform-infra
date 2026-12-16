"""Offline validation of the inert M8 wave-1 preview, never a deploy gate."""
import re
import sys

import yaml

NS = "m8-wave1-preview"
SERVICES = {"github-unified-mcp", "repo-research-sidecar"}
EXPECTED = ({("Deployment", n) for n in SERVICES}
            | {("Service", n) for n in SERVICES}
            | {("ConfigMap", "github-unified-mcp-config"),
               ("ServiceAccount", "m8-preview"),
               ("NetworkPolicy", "preview-deny-all")})


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def verify(docs):
    seen = set()
    for doc in docs:
        if doc is None:
            continue
        kind = doc["kind"]
        meta = doc["metadata"]
        name = meta["name"]
        key = (kind, name)
        require(key in EXPECTED and key not in seen, "unexpected/duplicate resource")
        seen.add(key)
        require(meta.get("namespace") == NS, "namespace mismatch")
        spec = doc.get("spec", {})
        if kind == "Service":
            require(spec.get("type", "ClusterIP") == "ClusterIP"
                    and not spec.get("externalIPs")
                    and not spec.get("externalName")
                    and all("nodePort" not in p for p in spec.get("ports", [])),
                    "external service")
        elif kind == "NetworkPolicy":
            require(spec.get("podSelector") == {}
                    and set(spec.get("policyTypes", [])) == {"Ingress", "Egress"}
                    and not spec.get("ingress") and not spec.get("egress"),
                    "network policy is not deny-all")
        elif kind == "ServiceAccount":
            require(doc.get("automountServiceAccountToken") is False
                    and not doc.get("secrets") and not doc.get("imagePullSecrets"),
                    "unexpected account credentials")
        elif kind == "ConfigMap":
            data = doc["data"]
            require(data.get("GITHUB_READ_ONLY") == "true"
                    and data.get("GITHUB_ENABLE_DANGEROUS_TOOLS") == "false"
                    and data.get("GITHUB_REQUIRE_ALLOWED_REPOS") == "true"
                    and data.get("GITHUB_ALLOWED_REPOS") == "",
                    "unsafe GitHub defaults")
        elif kind == "Deployment":
            require(spec.get("replicas") == 0, "preview must remain stopped")
            pod = spec["template"]["spec"]
            require(pod.get("serviceAccountName") == "m8-preview"
                    and pod.get("automountServiceAccountToken") is False,
                    "unexpected pod identity")
            require(not any(pod.get(k) for k in
                            ("hostNetwork", "hostPID", "hostIPC", "volumes",
                             "initContainers", "ephemeralContainers", "imagePullSecrets")),
                    "unexpected host or storage access")
            require(pod.get("securityContext", {}).get("runAsNonRoot") is True
                    and pod["securityContext"].get("runAsUser") == 100
                    and pod["securityContext"].get("runAsGroup") == 101
                    and pod["securityContext"].get("seccompProfile", {}).get("type") == "RuntimeDefault",
                    "pod hardening missing")
            require(len(pod["containers"]) == 1, "unexpected container")
            c = pod["containers"][0]
            image_name = "github-unified-mcp" if name == "github-unified-mcp" else "repo-research-mcp"
            require(re.fullmatch(r"ghcr\.io/vinicius-ssantos/" + image_name + r"@sha256:[0-9a-f]{64}", c["image"]),
                    "image is not pinned")
            if name == "repo-research-sidecar":
                require(c.get("command") == ["repo-research-mcp"] and not c.get("args"),
                        "sidecar must use its authenticated entrypoint")
                hosts = [e.get("value") for e in c.get("env", [])
                         if e.get("name") == "FASTMCP_ALLOWED_HOSTS"]
                require(hosts == ["repo-research-sidecar.m8-wave1-preview.svc.cluster.local:8081"],
                        "unexpected sidecar host allowlist")
            sec = c.get("securityContext", {})
            require(sec.get("allowPrivilegeEscalation") is False
                    and not sec.get("privileged")
                    and "ALL" in sec.get("capabilities", {}).get("drop", [])
                    and not sec.get("capabilities", {}).get("add"),
                    "container hardening missing")
            require(not c.get("volumeMounts") and not c.get("volumeDevices")
                    and all(not p.get("hostPort") for p in c.get("ports", [])),
                    "unexpected host access")
            expected_secret = ("m8-github-preview-unprovisioned" if name == "github-unified-mcp"
                               else "m8-research-preview-unprovisioned")
            refs = []
            for env in c.get("env", []):
                ref = env.get("valueFrom", {}).get("secretKeyRef")
                if ref:
                    refs.append(ref.get("name"))
            require(len(refs) == (2 if name == "github-unified-mcp" else 3)
                    and all(ref == expected_secret for ref in refs)
                    and all("secretRef" not in src for src in c.get("envFrom", [])),
                    "secret references not isolated")
    require(seen == EXPECTED, "missing resources")


if __name__ == "__main__":
    try:
        verify(yaml.safe_load_all(sys.stdin))
    except (ValueError, KeyError, TypeError, yaml.YAMLError):
        print("M8_PREVIEW=BLOCKED", file=sys.stderr)
        sys.exit(1)
    print("M8_PREVIEW=PASS_OFFLINE_ONLY")
