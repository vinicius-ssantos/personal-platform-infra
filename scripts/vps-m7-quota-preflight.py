#!/usr/bin/env python3
"""Offline M7 quota reservation planner. Reads snapshots only; never calls kubectl."""
import argparse
from decimal import Decimal
import json
import sys

EXPECTED = {
    ("data", "data-budget"), ("edge", "edge-budget"),
    ("edge-connector", "connector-budget"), ("mcp", "platform-budget"),
    ("bff", "platform-budget"), ("vos", "platform-budget"),
    ("monitoring", "platform-budget"),
}
DONOR = ("bff", "platform-budget")
BEFORE = {
    "requests.cpu": "100m", "requests.memory": "512Mi",
    "limits.cpu": "200m", "limits.memory": "1Gi",
    "pods": "12", "services.nodeports": "0", "services.loadbalancers": "0",
}
# Reserve the entire BFF CPU limit during the short synthetic exercise.
# BFF is deliberately unavailable for scheduling until rollback.
REDUCED = dict(BEFORE, **{
    "requests.cpu": "0", "limits.cpu": "0",
    "requests.memory": "416Mi", "limits.memory": "768Mi",
})
CANARY = {
    "requests.cpu": "75m", "requests.memory": "96Mi",
    "limits.cpu": "200m", "limits.memory": "256Mi",
    "pods": "3", "services.nodeports": "0", "services.loadbalancers": "0",
    "persistentvolumeclaims": "0", "requests.storage": "0",
}


def quantity(value, units):
    if not isinstance(value, str):
        raise ValueError("quantity must be a string")
    for suffix, multiplier in units:
        if value.endswith(suffix):
            result = Decimal(value[:-len(suffix)]) * multiplier
            break
    else:
        result = Decimal(value)
        if units == CPU:
            result *= 1000
        elif result != 0:
            raise ValueError("unsupported memory quantity")
    if not result.is_finite() or result < 0:
        raise ValueError("invalid quota quantity")
    return result


CPU = (("m", Decimal(1)),)
MEM = (("Gi", Decimal(1024)), ("Mi", Decimal(1)))


def items(snapshot, key):
    value = snapshot[key]
    if not isinstance(value, dict) or not isinstance(value.get("items"), list):
        raise ValueError("invalid snapshot: " + key)
    if any(not isinstance(x, dict) for x in value["items"]):
        raise ValueError("invalid snapshot item: " + key)
    return value["items"]


def validate_totals(hards, cpu, mem):
    total_cpu = total_mem = Decimal(0)
    for hard in hards:
        c = quantity(hard["limits.cpu"], CPU)
        m = quantity(hard["limits.memory"], MEM)
        if quantity(hard["requests.cpu"], CPU) > c or quantity(hard["requests.memory"], MEM) > m:
            raise ValueError("quota requests exceed limits")
        if hard.get("services.nodeports") != "0" or hard.get("services.loadbalancers") != "0":
            raise ValueError("public service quota is not zero")
        total_cpu += c
        total_mem += m
    if total_cpu != cpu or total_mem != mem:
        raise ValueError("unexpected aggregate CPU or memory budget")


def validate(snapshot, phase):
    if phase not in ("reserve", "restore"):
        raise ValueError("unknown phase")
    namespaces = [x["metadata"]["name"] for x in items(snapshot, "namespaces")]
    if len(namespaces) != len(set(namespaces)) or "bff" not in namespaces or "m7-canary" in namespaces:
        raise ValueError("namespace missing, duplicated or canary still exists")
    # Explicitly require inventories even when empty. No HPA, controller,
    # pod or job may be present in the donor; inspect custom scalers separately.
    if items(snapshot, "donor_pods") or items(snapshot, "donor_controllers"):
        raise ValueError("donor is not empty")
    quotas = {}
    for x in items(snapshot, "quotas"):
        meta = x["metadata"]
        key = (meta["namespace"], meta["name"])
        if key in quotas:
            raise ValueError("duplicate quota")
        if x["status"]["hard"] != x["spec"]["hard"]:
            raise ValueError("quota status drift")
        quotas[key] = x
    if set(quotas) != EXPECTED:
        raise ValueError("unexpected quotas")
    donor = quotas[DONOR]
    before = BEFORE if phase == "reserve" else REDUCED
    after = REDUCED if phase == "reserve" else BEFORE
    if donor["spec"]["hard"] != before:
        raise ValueError("donor quota drift")
    used = donor["status"]["used"]
    if set(used) != set(before) or any(Decimal(str(v)) != 0 for v in used.values()):
        raise ValueError("donor quota usage not zero or stale")
    current = [x["spec"]["hard"] for x in quotas.values()]
    validate_totals(current, 3000 if phase == "reserve" else 2800,
                    9216 if phase == "reserve" else 8960)
    final = [after if key == DONOR else x["spec"]["hard"] for key, x in quotas.items()]
    if phase == "reserve":
        final.append(CANARY)
    validate_totals(final, 3000, 9216)
    meta = donor["metadata"]
    if not all(isinstance(meta.get(k), str) and meta[k] for k in ("uid", "resourceVersion")):
        raise ValueError("missing quota identity")
    patch = [
        {"op": "test", "path": "/metadata/uid", "value": meta["uid"]},
        {"op": "test", "path": "/metadata/resourceVersion", "value": meta["resourceVersion"]},
        {"op": "test", "path": "/spec/hard", "value": dict(before)},
        {"op": "replace", "path": "/spec/hard", "value": dict(after)},
    ]
    result = {"phase": phase, "donor": {"namespace": DONOR[0], "name": DONOR[1]},
              "patch": patch, "final_limits_mcpu": 3000, "final_limits_mib": 9216,
              "applied": False}
    if phase == "reserve":
        result["canary_quota"] = {
            "apiVersion": "v1", "kind": "ResourceQuota",
            "metadata": {"namespace": "m7-canary", "name": "canary-budget"},
            "spec": {"hard": dict(CANARY)},
        }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("reserve", "restore"))
    args = parser.parse_args()
    try:
        result = validate(json.load(sys.stdin), args.phase)
    except (ValueError, KeyError, TypeError, ArithmeticError) as exc:
        print("REFUSED: " + str(exc), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
