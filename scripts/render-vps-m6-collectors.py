#!/usr/bin/env python3
"""Render ONLY the three scanned M6 collector images from the isolated overlay.

Input: kubectl kustomize k8s/bootstrap/vps-m6-monitoring.
Never execute Kubernetes commands. Reject unexpected resources and images.
"""
import sys
from pathlib import Path
import yaml

IMAGES = {
    "prometheus": "prom/prometheus:v3.17.0@sha256:a6f2ddb4d32d78318cb4b13444db5bc15121785be19b74599ae1067a9a20761c",
    "loki": "grafana/loki:3.7.11@sha256:4c86f2ad5003304c8da84d29da2279b04eb999d716f8089c88e4fa4a44b0781e",
    "alloy": "grafana/alloy:v1.23.0@sha256:b209f37fad4426ba7ce4bc9911a5b4db3d369502543558845c7d3699fd48fb74",
}
EXCLUDE = {("Deployment","grafana"),("Service","grafana"),
           ("ConfigMap","grafana-alerting"),("ConfigMap","grafana-datasources"),
           ("PersistentVolume","m6-grafana"),("PersistentVolumeClaim","grafana-data")}
ALLOWED = {"Namespace","ServiceAccount","Role","RoleBinding","ConfigMap","Service",
           "PersistentVolume","PersistentVolumeClaim","Deployment","NetworkPolicy"}

def render(docs):
    result = []
    seen = set()
    omitted = set()
    for x in docs:
        if not x:
            continue
        kind, name = x["kind"], x["metadata"]["name"]
        key = kind, name
        if kind not in ALLOWED:
            raise ValueError("unexpected resource kind")
        if key in EXCLUDE:
            omitted.add(key)
            continue
        ns = x["metadata"].get("namespace")
        if kind in {"Role","RoleBinding"} and ns != "monitoring":
            continue
        if kind not in {"Namespace","PersistentVolume"} and ns != "monitoring":
            raise ValueError("unexpected namespace")
        if kind == "Namespace" and name != "monitoring":
            raise ValueError("unexpected namespace object")
        if kind == "Deployment":
            if name not in IMAGES or name in seen:
                raise ValueError("unexpected or duplicate deployment")
            seen.add(name)
            spec = x["spec"]["template"]["spec"]
            if spec.get("initContainers") or len(spec["containers"]) != 1:
                raise ValueError("unexpected container")
            c = spec["containers"][0]
            if c["name"] != name or c["image"].split(":")[0] != IMAGES[name].split(":")[0]:
                raise ValueError("unexpected image repository")
            c["image"] = IMAGES[name]
        if key == ("ConfigMap","alloy-config"):
            cfg = x["data"]["config.alloy"]
            old = '["mcp", "bff", "vos", "monitoring", "edge", "edge-connector", "data"]'
            if cfg.count(old) != 2:
                raise ValueError("unexpected Alloy discovery config")
            # Pilot: no application namespaces, no cross-namespace logs.
            anchor = 'prometheus.scrape "alloy" {'
            if cfg.count(anchor) != 1:
                raise ValueError("missing Alloy self-scrape")
            cfg = cfg.replace(old, '["monitoring"]')
            self_target = 'targets         = prometheus.exporter.self.alloy.targets'
            if cfg.count(self_target) != 1:
                raise ValueError("unexpected Alloy self target")
            # The exporter sets job=integrations/self, which takes precedence
            # over scrape job_name. Rewrite the target label explicitly.
            cfg = cfg.replace(self_target, 'targets         = discovery.relabel.m6_self.output')
            cfg += '''\n\ndiscovery.relabel "m6_self" {
  targets = prometheus.exporter.self.alloy.targets
  rule {
    target_label = "job"
    replacement = "m6-alloy"
  }
}\n'''
            x["data"]["config.alloy"] = cfg
        if key == ("ConfigMap","prometheus-config"):
            cfg = yaml.safe_load(x["data"]["prometheus.yml"])
            if "rule_files" in cfg:
                raise ValueError("unexpected preexisting rule files")
            cfg["rule_files"] = ["/etc/prometheus/m6-alerts.yml"]
            x["data"]["prometheus.yml"] = yaml.safe_dump(cfg, sort_keys=False)
            rulepath = Path(__file__).resolve().parents[1] / "k8s/bootstrap/vps-m6-monitoring/collector-rules/m6-alerts.yml"
            x["data"]["m6-alerts.yml"] = rulepath.read_text(encoding="utf-8")
        result.append(x)
    if seen != set(IMAGES) or omitted != EXCLUDE:
        raise ValueError("incomplete collector phase")
    return result

if __name__ == "__main__":
    yaml.safe_dump_all(render(yaml.safe_load_all(sys.stdin)), sys.stdout, sort_keys=False)
