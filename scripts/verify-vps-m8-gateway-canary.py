"""Structural checks for the isolated M8 Gateway runtime canary."""
import sys

import yaml

NS = "mcp"
IMAGE = "ghcr.io/vinicius-ssantos/central-mcp-gateway:v0.54.0@sha256:1c92d268915898a01d617348fc0e7e0e967b53d84e1aed94eefc30042b9ba078"
EXPECTED = {
    ("ConfigMap", "m8-gateway-canary-config"),
    ("Deployment", "m8-gateway-canary"), ("Service", "m8-gateway-canary"),
    ("Deployment", "m8-gateway-redis"), ("Service", "m8-gateway-redis"),
    ("ServiceAccount", "m8-gateway-canary"),
    ("NetworkPolicy", "m8-gateway-canary-deny-all"),
    ("NetworkPolicy", "m8-gateway-canary-allow-cloudflared"),
    ("NetworkPolicy", "m8-gateway-canary-allow-redis"),
    ("NetworkPolicy", "m8-gateway-canary-redis-ingress"),
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _milli(value):
    value = str(value)
    return int(value[:-1]) if value.endswith("m") else int(float(value) * 1000)


def verify(docs):
    resources = {}
    for doc in docs:
        if not doc:
            continue
        meta = doc["metadata"]
        key = (doc["kind"], meta["name"])
        require(key in EXPECTED and key not in resources, "unexpected or duplicate resource")
        require(meta.get("namespace") == NS, "namespace mismatch")
        resources[key] = doc
    require(set(resources) == EXPECTED, "missing required resource")
    require(not any(doc["kind"] == "Ingress" for doc in docs if doc), "canary must not add Ingress")
    require(not any(doc.get("spec", {}).get("type") in {"NodePort", "LoadBalancer"}
                    for doc in docs if doc and doc["kind"] == "Service"),
            "canary Services must remain ClusterIP")
    require(not any(doc["kind"] == "Secret" for doc in docs if doc),
            "synthetic Secret must be provisioned out of band, never committed")

    config = resources[("ConfigMap", "m8-gateway-canary-config")]["data"]
    require(config.get("GATEWAY_PUBLIC_BASE_URL") == "https://m8-gateway.vinissiuss.io"
            and config.get("GATEWAY_OAUTH_ISSUER") == "https://m8-gateway.vinissiuss.io",
            "canary must advertise only the dedicated M8 hostname")
    require(config.get("GATEWAY_UPSTREAM_LIFECYCLE") ==
            "github:disabled,repo-research:disabled,deploy:disabled,social:disabled,vos:disabled,sandbox:disabled,higgsfield:disabled",
            "all upstreams must remain disabled")
    require(config.get("GATEWAY_TOOL_ALLOWLIST") ==
            "gateway.status,gateway.upstream_capabilities",
            "canary tool allowlist must remain read-only")
    require(config.get("GATEWAY_OWNER_MODE_ENABLED") == "false",
            "owner mode must remain disabled")
    require("GATEWAY_REDIS_URL" not in config,
            "Redis credentials must come from the synthetic Secret")

    gateway = resources[("Deployment", "m8-gateway-canary")]["spec"]
    pod = gateway["template"]["spec"]
    container = pod["containers"][0]
    require(gateway.get("replicas") == 1 and pod.get("serviceAccountName") == "m8-gateway-canary"
            and pod.get("automountServiceAccountToken") is False,
            "Gateway candidate identity or replica count changed")
    require(gateway.get("strategy", {}).get("type") == "Recreate",
            "single-replica canary must not exceed the existing MCP CPU quota during rollout")
    require(container.get("image") == IMAGE and container.get("imagePullPolicy") == "IfNotPresent",
            "Gateway must use the independently qualified immutable artifact")
    require(container.get("securityContext", {}).get("readOnlyRootFilesystem") is True
            and container["securityContext"].get("allowPrivilegeEscalation") is False
            and "ALL" in container["securityContext"].get("capabilities", {}).get("drop", []),
            "Gateway hardening missing")
    refs = [env.get("valueFrom", {}).get("secretKeyRef", {}).get("name")
            for env in container.get("env", []) if env.get("valueFrom", {}).get("secretKeyRef")]
    require(refs and set(refs) == {"cap-m8-gateway-canary-secrets"},
            "candidate must use only synthetic canary credentials")

    deployments = [doc for doc in docs if doc and doc["kind"] == "Deployment"]
    total_cpu = sum(_milli(c["resources"]["limits"]["cpu"])
                    for d in deployments for c in d["spec"]["template"]["spec"]["containers"])
    require(total_cpu <= 200, "canary CPU limits exceed the existing MCP quota")

    deny = resources[("NetworkPolicy", "m8-gateway-canary-deny-all")]["spec"]
    require(deny.get("podSelector") == {"matchLabels": {"m8-candidate": "true"}}
            and deny.get("policyTypes") == ["Ingress", "Egress"]
            and deny.get("ingress") == [] and deny.get("egress") == [],
            "candidate default deny policy changed")
    public_ingress = resources[("NetworkPolicy", "m8-gateway-canary-allow-cloudflared")]["spec"]
    expected_from = [{
        "namespaceSelector": {"matchLabels": {"kubernetes.io/metadata.name": "edge-connector"}},
        "podSelector": {"matchLabels": {"app": "platform-connector"}},
    }]
    require(public_ingress.get("podSelector") == {"matchLabels": {"app": "m8-gateway-canary"}}
            and public_ingress.get("policyTypes") == ["Ingress"]
            and public_ingress.get("ingress") == [{"from": expected_from, "ports": [
                {"protocol": "TCP", "port": 8080}]}],
            "public ingress must be limited to Cloudflare Tunnel pods and Gateway HTTP")
    allow = resources[("NetworkPolicy", "m8-gateway-canary-allow-redis")]["spec"]
    require(allow.get("podSelector") == {"matchLabels": {"app": "m8-gateway-canary"}}
            and allow.get("policyTypes") == ["Egress"] and len(allow.get("egress", [])) == 2,
            "Gateway egress must be limited to Redis and cluster DNS")
    redis_ingress = resources[("NetworkPolicy", "m8-gateway-canary-redis-ingress")]["spec"]
    require(redis_ingress.get("podSelector") == {"matchLabels": {"app": "m8-gateway-redis"}}
            and redis_ingress.get("ingress", [])[0].get("from", [])[0].get(
                "podSelector", {}).get("matchLabels", {}).get("app") == "m8-gateway-canary",
            "Redis may accept connections only from the Gateway canary")


if __name__ == "__main__":
    verify([doc for doc in yaml.safe_load_all(sys.stdin) if doc])
    print("M8_GATEWAY_CANARY=PASS_OFFLINE_ONLY")
