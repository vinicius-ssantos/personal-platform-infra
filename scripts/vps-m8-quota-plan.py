#!/usr/bin/env python3
"""M8 hypothetical quota redistribution, never applies cluster mutations.

The candidate profile consumes the full existing hard-quota budget. It is not
qualified for production until workload measurements, M6/M7 and authorization
gates pass. Input is a fresh read-only snapshot, not a credential or kubeconfig.
"""
import argparse
from decimal import Decimal
import json
import sys

# Observed baseline (2026-12-16). Units: millicores. No memory/storage changes.
BASE = {
    ("bff", "platform-budget"): (100, 200),
    ("data", "data-budget"): (500, 1000),
    ("edge-connector", "connector-budget"): (75, 150),
    ("edge", "edge-budget"): (175, 350),
    ("mcp", "platform-budget"): (100, 200),
    ("monitoring", "platform-budget"): (250, 1000),
    ("vos", "platform-budget"): (50, 100),
}
# Hypothesis only: 200+100 from dormant namespaces, 200+200+100 from
# active reserves. The latter MUST be separately capacity-qualified.
TARGET = dict(BASE)
TARGET.update({
    ("bff", "platform-budget"): (0, 0),
    ("vos", "platform-budget"): (0, 0),
    ("data", "data-budget"): (500, 800),
    ("monitoring", "platform-budget"): (250, 800),
    ("edge", "edge-budget"): (175, 250),
    ("mcp", "platform-budget"): (100, 1000),
})
MCP = ("mcp", "platform-budget")
DORMANT = {"bff", "vos"}
ACTIVE = {"data", "edge", "edge-connector", "monitoring"}
# Minimum candidate headroom above declared current limits, not measured CPU.
HEADROOM = {"data": 100, "monitoring": 100, "edge": 50, "edge-connector": 50}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def cpu(value):
    require(isinstance(value, str), "CPU quantity must be a string")
    result = Decimal(value[:-1]) if value.endswith("m") else Decimal(value) * 1000
    require(result.is_finite() and result >= 0 and result == result.to_integral_value(),
            "invalid CPU quantity")
    return int(result)


def memory(value):
    require(isinstance(value, str), "memory quantity must be a string")
    if value.endswith("Gi"):
        result = Decimal(value[:-2]) * 1024
    elif value.endswith("Mi"):
        result = Decimal(value[:-2])
    else:
        result = Decimal(value) / (1024 * 1024)
    require(result.is_finite() and result >= 0, "invalid memory quantity")
    return result


def entries(snapshot, name):
    value = snapshot[name]
    require(isinstance(value, dict) and isinstance(value.get("items"), list),
            "missing inventory: " + name)
    require(all(isinstance(item, dict) for item in value["items"]),
            "invalid inventory: " + name)
    return value["items"]


def validate(snapshot, phase):
    require(phase in {"reserve", "restore"}, "unknown phase")
    before, after = (BASE, TARGET) if phase == "reserve" else (TARGET, BASE)
    namespaces = [item["metadata"]["name"] for item in entries(snapshot, "namespaces")]
    require(len(namespaces) == len(set(namespaces)), "duplicate namespaces")
    require(set(ns for ns, _ in BASE) <= set(namespaces), "missing platform namespace")
    require(not {"m7-canary", "m8-wave1-preview"}.intersection(namespaces),
            "another reservation or preview namespace exists")
    # Inventories must be explicitly collected, including custom scalers and
    # reconciler review. An empty standard-controller list alone is insufficient.
    for ns in sorted(DORMANT | {"mcp"}):
        require(not entries(snapshot, ns + "_pods"), "namespace has pods: " + ns)
        require(not entries(snapshot, ns + "_controllers"), "namespace has controllers: " + ns)
    require(snapshot.get("custom_controller_review") == "no_pending_reconciliation",
            "custom controller/reconciler review missing")
    quotas = {}
    for item in entries(snapshot, "quotas"):
        meta = item["metadata"]
        key = (meta["namespace"], meta["name"])
        require(key not in quotas, "duplicate quota")
        require(item["status"]["hard"] == item["spec"]["hard"], "quota status drift")
        require(not meta.get("deletionTimestamp"), "quota deletion in progress")
        quotas[key] = item
    require(set(quotas) == set(BASE), "unexpected quota topology")
    mem_total = sum(memory(q["spec"]["hard"]["limits.memory"]) for q in quotas.values())
    require(mem_total == 9216, "unexpected aggregate memory quota")
    require(sum(v[1] for v in before.values()) == sum(v[1] for v in after.values()) == 3000,
            "aggregate CPU budget mismatch")
    patches = []
    for key in sorted(quotas):
        q = quotas[key]
        ns, name = key
        hard, used = q["spec"]["hard"], q["status"]["used"]
        require(set(used) == set(hard), "quota usage incomplete: " + ns)
        require(hard.get("services.nodeports") == hard.get("services.loadbalancers") == "0",
                "public service quota changed")
        require(cpu(hard["requests.cpu"]) == before[key][0] and
                cpu(hard["limits.cpu"]) == before[key][1], "CPU quota drift: " + ns)
        require(memory(used["requests.memory"]) <= memory(hard["requests.memory"]) <=
                memory(hard["limits.memory"]), "memory request quota mismatch: " + ns)
        require(memory(used["limits.memory"]) <= memory(hard["limits.memory"]),
                "memory limit quota mismatch: " + ns)
        req, lim = after[key]
        require(cpu(used["requests.cpu"]) <= req <= lim and cpu(used["limits.cpu"]) <= lim,
                "candidate below declared usage: " + ns)
        if ns in ACTIVE and phase == "reserve":
            require(lim - cpu(used["limits.cpu"]) >= HEADROOM[ns],
                    "candidate headroom insufficient: " + ns)
        if ns in DORMANT | {"mcp"}:
            require(all(Decimal(str(v)) == 0 for v in used.values()), "namespace not empty: " + ns)
        if before[key] == after[key]:
            continue
        meta = q["metadata"]
        require(all(isinstance(meta.get(k), str) and meta[k] for k in ("uid", "resourceVersion")),
                "missing quota concurrency identity")
        desired = dict(hard)
        desired["requests.cpu"] = f"{req}m" if req else "0"
        desired["limits.cpu"] = f"{lim}m" if lim else "0"
        patches.append({"namespace": ns, "name": name, "patch": [
            {"op": "test", "path": "/metadata/uid", "value": meta["uid"]},
            {"op": "test", "path": "/metadata/resourceVersion", "value": meta["resourceVersion"]},
            {"op": "test", "path": "/spec/hard", "value": hard},
            {"op": "replace", "path": "/spec/hard", "value": desired},
        ]})
    # Decrease aggregate reservations first. On rollback MCP must be empty
    # and its quota shrunk first. Re-read each resourceVersion before any apply.
    patches.sort(key=lambda p: (p["namespace"] == "mcp") if phase == "reserve"
                 else (p["namespace"] != "mcp"))
    return {"phase": phase, "applied": False, "promotion_allowed": False,
            "final_limits_mcpu": 3000, "final_limits_mib": 9216,
            "candidate_mcp_mcpu": after[MCP][1], "patches": patches,
            "blocking_gates": ["M6/M7 closure", "representative simultaneous load",
                               "active reserve and dormant service capacity policy",
                               "artifact trust and risk qualification",
                               "server dry-run, fresh snapshot and authorized apply"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("reserve", "restore"))
    args = parser.parse_args()
    try:
        print(json.dumps(validate(json.load(sys.stdin), args.phase), indent=2))
    except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
        print("REFUSED: " + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
