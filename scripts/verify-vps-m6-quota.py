#!/usr/bin/env python3
"""Fail-closed, read-only preflight for M6 quota changes.

Input: kubectl get resourcequota -A -o json (live or fixture).
The desired and rollback files are reviewed separately and never applied here.
"""
from decimal import Decimal
from pathlib import Path
import json
import sys
import yaml

ROOT = Path(__file__).resolve().parents[1]
PREP = ROOT / "k8s/bootstrap/vps-m6-monitoring"
def cpu(value):
    value = str(value)
    return Decimal(value[:-1]) if value.endswith("m") else Decimal(value) * 1000

def mem(value):
    value = str(value)
    if value.endswith("Gi"):
        return Decimal(value[:-2]) * 1024
    if value.endswith("Mi"):
        return Decimal(value[:-2])
    if value == "0":
        return Decimal(0)
    raise ValueError("unsupported memory quantity")

def key(item):
    m = item["metadata"]
    return m["namespace"], m["name"]

def read_yaml(name):
    return {key(x):x["spec"]["hard"] for x in yaml.safe_load_all((PREP / name).read_text(encoding="utf-8")) if x}

def verify(live, desired, rollback):
    items = {key(x):x for x in live["items"]}
    expected = set(rollback) | {("data","data-budget"),("edge","edge-budget"),("edge-connector","connector-budget")}
    if set(items) != expected or set(desired) != set(rollback):
        raise ValueError("unexpected quotas; review before proceeding")
    for k, before in rollback.items():
        item = items[k]
        if item["spec"]["hard"] != before or item["status"]["hard"] != before:
            raise ValueError(f"quota drift or stale status: {k}")
        used = item["status"]["used"]
        if set(used) != set(before) or any(Decimal(str(v)) != 0 for v in used.values()):
            raise ValueError(f"namespace not empty: {k}")
    final = {k:desired.get(k, x["spec"]["hard"]) for k,x in items.items()}
    if sum(cpu(x["limits.cpu"]) for x in final.values()) != 3000:
        raise ValueError("aggregate CPU not exactly 3000m")
    if sum(mem(x["limits.memory"]) for x in final.values()) != 9216:
        raise ValueError("aggregate memory not exactly 9Gi")
    for k,x in final.items():
        if x.get("services.nodeports") != "0" or x.get("services.loadbalancers") != "0":
            raise ValueError(f"public service quota changed: {k}")
        if cpu(x["requests.cpu"]) > cpu(x["limits.cpu"]) or mem(x["requests.memory"]) > mem(x["limits.memory"]):
            raise ValueError(f"requests exceed limits: {k}")
    mon = final[("monitoring","platform-budget")]
    if mon["persistentvolumeclaims"] != "3" or mon["requests.storage"] != "7Gi":
        raise ValueError("monitoring storage quota mismatch")
    print("PASS preflight: empty application/monitoring namespaces, CPU 3000m, RAM 9216Mi, storage 7Gi, public service quota zero")

if __name__ == "__main__":
    verify(json.load(sys.stdin), read_yaml("quota-plan.yaml"), read_yaml("quota-rollback.yaml"))
