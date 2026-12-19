"""Structural offline checks for the M8 egress-proxy canary (not runtime proof)."""
import sys

import yaml

NS = "mcp"
PROXY_IMAGE = "localhost/m8-squid-ubuntu:7.7-0ubuntu0.26.04.2-ci@sha256:0558f275f6b6d0f36bdc0745e06e2625fe335c39e95b7b01baeefed6c3479017"
CLIENTS = {"github-unified-mcp", "repo-research-sidecar"}
POLICIES = {
    "allow-platform-ingress",
    "m8-egress-client-allow-only-proxy",
    "m8-egress-proxy-allow-github-api",
    "m8-egress-proxy-ingress",
    "preview-deny-all",
}
EXPECTED = (
    {("Deployment", name) for name in CLIENTS | {"m8-egress-proxy"}}
    | {("Service", name) for name in CLIENTS | {"m8-egress-proxy"}}
    | {("NetworkPolicy", name) for name in POLICIES}
    | {("ConfigMap", "github-unified-mcp-config"), ("ConfigMap", "m8-egress-proxy-config")}
    | {("ServiceAccount", "m8-preview")}
)
PRIVATE_CIDRS = {
    "0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8",
    "169.254.0.0/16", "172.16.0.0/12", "187.127.1.80/32",
    "192.168.0.0/16", "198.18.0.0/15", "224.0.0.0/4", "240.0.0.0/4",
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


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

    service = resources[("Service", "m8-egress-proxy")]["spec"]
    require(service.get("type", "ClusterIP") == "ClusterIP"
            and not service.get("externalIPs") and not service.get("externalName")
            and all("nodePort" not in p for p in service.get("ports", []))
            and service.get("ports") == [{"name": "proxy", "port": 3128, "protocol": "TCP", "targetPort": "proxy"}],
            "proxy service must be internal ClusterIP only")

    ingress = resources[("NetworkPolicy", "allow-platform-ingress")]["spec"]
    require(ingress.get("podSelector") == {"matchLabels": {"m8-egress-client": "true"}}
            and ingress.get("policyTypes") == ["Ingress"]
            and len(ingress.get("ingress", [])) == 1
            and ingress["ingress"][0].get("ports") == [
                {"protocol": "TCP", "port": 8765},
                {"protocol": "TCP", "port": 8081},
            ], "shared ingress policy must be narrowed to the two M8 client ports")
    ingress_peers = ingress["ingress"][0].get("from", [])
    require(len(ingress_peers) == 4
            and ingress_peers[0].get("namespaceSelector", {}).get("matchLabels", {}).get(
                "kubernetes.io/metadata.name") == "kube-system"
            and ingress_peers[1].get("namespaceSelector", {}).get("matchLabels", {}).get(
                "kubernetes.io/metadata.name") == "keda"
            and ingress_peers[2].get("namespaceSelector", {}).get("matchLabels", {}).get(
                "kubernetes.io/metadata.name") == "bff"
            and ingress_peers[3].get("podSelector", {}).get("matchLabels", {}).get(
                "m8-egress-client") == "true",
            "M8 client ingress sources changed")

    cm = resources[("ConfigMap", "m8-egress-proxy-config")]["data"]
    conf = cm.get("squid.conf", "")
    require("acl allowed_github_api dstdomain -n api.github.com" in conf
            and "http_access allow CONNECT allowed_github_api" in conf
            and "http_access deny all" in conf
            and "acl SSL_ports port 443\n" in conf
            and "http_access deny CONNECT !SSL_ports" in conf
            and "http_access deny !CONNECT" in conf,
            "Squid must permit only CONNECT to exact GitHub API host on 443")
    require("http_port 3128" in conf and "cache deny all" in conf,
            "unexpected proxy listener or caching")

    proxy = resources[("Deployment", "m8-egress-proxy")]["spec"]
    require(proxy.get("replicas") == 1, "proxy replica count changed")
    pod = proxy["template"]["spec"]
    c = pod["containers"][0]
    require(c.get("image") == PROXY_IMAGE and len(pod["containers"]) == 1,
            "proxy image must be pinned")
    require(c.get("command") == ["/bin/sh", "-c"]
            and c.get("args") == ["rm -f /tmp/squid.pid && exec /usr/sbin/squid -N -f /etc/squid/squid.conf"],
            "proxy must remove stale PID state and exec Squid in foreground")
    require(pod.get("serviceAccountName") == "m8-preview"
            and pod.get("automountServiceAccountToken") is False
            and pod.get("securityContext", {}).get("runAsNonRoot") is True
            and pod.get("securityContext", {}).get("runAsUser") == 13
            and c.get("securityContext", {}).get("readOnlyRootFilesystem") is True
            and c["securityContext"].get("allowPrivilegeEscalation") is False
            and "ALL" in c["securityContext"].get("capabilities", {}).get("drop", []),
            "proxy hardening missing")
    require(c.get("resources", {}).get("limits") == {"cpu": "50m", "memory": "256Mi"},
            "unexpected proxy resource limits")
    require(not pod.get("hostNetwork") and not pod.get("imagePullSecrets")
            and all("hostPath" not in v for v in pod.get("volumes", [])),
            "proxy host access or external credentials found")

    for name in CLIENTS:
        dep = resources[("Deployment", name)]["spec"]
        cpod = dep["template"]["spec"]
        labels = dep["template"].get("metadata", {}).get("labels", {})
        require(labels.get("m8-egress-client") == "true", "M8 client label missing")
        env = {e["name"]: e.get("value") for e in cpod["containers"][0].get("env", [])}
        require(env.get("HTTPS_PROXY") == "http://m8-egress-proxy.mcp.svc.cluster.local:3128"
                and env.get("HTTP_PROXY") == env.get("HTTPS_PROXY")
                and env.get("https_proxy") == env.get("HTTPS_PROXY")
                and env.get("http_proxy") == env.get("HTTPS_PROXY"),
                "M8 clients must explicitly use the proxy")

    client_egress = resources[("NetworkPolicy", "m8-egress-client-allow-only-proxy")]["spec"]
    require(client_egress.get("podSelector") == {"matchLabels": {"m8-egress-client": "true"}}
            and client_egress.get("policyTypes") == ["Egress"]
            and len(client_egress.get("egress", [])) == 2,
            "client egress must be restricted to proxy and DNS")
    proxy_egress = resources[("NetworkPolicy", "m8-egress-proxy-allow-github-api")]["spec"]
    rules = proxy_egress.get("egress", [])
    public = next((r for r in rules if any("ipBlock" in peer for peer in r.get("to", []))), None)
    require(proxy_egress.get("podSelector") == {"matchLabels": {"app": "m8-egress-proxy"}}
            and proxy_egress.get("policyTypes") == ["Egress"] and public is not None,
            "proxy egress policy missing")
    ipblock = next(peer["ipBlock"] for peer in public["to"] if "ipBlock" in peer)
    require(ipblock.get("cidr") == "0.0.0.0/0" and PRIVATE_CIDRS <= set(ipblock.get("except", []))
            and public.get("ports") == [{"protocol": "TCP", "port": 443}],
            "proxy public egress must be TCP/443 and exclude private/reserved ranges")


if __name__ == "__main__":
    try:
        verify(yaml.safe_load_all(sys.stdin))
    except (ValueError, KeyError, TypeError, yaml.YAMLError):
        print("M8_EGRESS_PROXY=BLOCKED", file=sys.stderr)
        sys.exit(1)
    print("M8_EGRESS_PROXY=PASS_OFFLINE_ONLY")
