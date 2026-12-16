#!/usr/bin/env python3
"""M7 offline release planner. Never contacts a cluster or a registry."""
import argparse
import json
import re
import sys
from pathlib import Path
import yaml

NS = "m7-canary"
APP = "platform-vps-canary"
REPO = "ghcr.io/vinicius-ssantos/platform-vps-canary"
IMAGE = re.compile(re.escape(REPO) + r"@sha256:[0-9a-f]{64}\Z")
DIGEST = re.compile(r"^.+@sha256:[0-9a-f]{64}$")

def inventory(docs):
    records = []
    for doc in docs:
        if not doc:
            continue
        kind = doc.get("kind")
        spec = doc.get("spec", {})
        if kind == "CronJob":
            pod = spec["jobTemplate"]["spec"]["template"]["spec"]
        elif kind in {"Deployment", "StatefulSet", "DaemonSet", "Job", "ReplicaSet"}:
            pod = spec["template"]["spec"]
        elif kind == "Pod":
            pod = spec
        else:
            continue
        for field in ("containers", "initContainers", "ephemeralContainers"):
            for c in pod.get(field, []):
                image = c["image"]
                records.append({"namespace": doc["metadata"].get("namespace", "default"),
                                "workload": doc["metadata"]["name"], "kind": kind,
                                "container": c["name"], "image": image,
                                "immutable": bool(DIGEST.fullmatch(image))})
    return records

def plan(deployment, expected, desired):
    if not IMAGE.fullmatch(expected) or not IMAGE.fullmatch(desired) or expected == desired:
        raise ValueError("distinct approved-repository digests required")
    meta = deployment["metadata"]
    spec = deployment["spec"]
    if deployment.get("kind") != "Deployment" or deployment.get("apiVersion") != "apps/v1":
        raise ValueError("unexpected resource kind")
    if meta.get("namespace") != NS or meta.get("name") not in {APP+"-stable", APP+"-candidate"}:
        raise ValueError("outside dedicated fixture scope")
    if meta.get("deletionTimestamp") or spec.get("replicas") != 1:
        raise ValueError("unexpected lifecycle or replica count")
    if not meta.get("uid") or not meta.get("resourceVersion"):
        raise ValueError("missing concurrency evidence")
    pod = spec["template"]["spec"]
    containers = pod["containers"]
    if len(containers) != 1 or containers[0]["name"] != "canary" or containers[0]["image"] != expected:
        raise ValueError("image drift or unexpected container")
    if pod.get("initContainers") or pod.get("ephemeralContainers") or pod.get("hostNetwork") or pod.get("automountServiceAccountToken") is not False:
        raise ValueError("unexpected pod topology")
    # Atomic tests evaluated by Kubernetes with the replace. No wildcard path.
    return [
        {"op":"test","path":"/metadata/uid","value":meta["uid"]},
        {"op":"test","path":"/metadata/resourceVersion","value":meta["resourceVersion"]},
        {"op":"test","path":"/spec/template/spec/containers/0/name","value":"canary"},
        {"op":"test","path":"/spec/template/spec/containers/0/image","value":expected},
        {"op":"replace","path":"/spec/template/spec/containers/0/image","value":desired},
    ]

def ready(deployment, image):
    if not IMAGE.fullmatch(image):
        return False
    try:
        s=deployment["status"]
        meta=deployment["metadata"]
        spec=deployment["spec"]
        return (meta["namespace"] == NS and meta["name"] in {APP+"-stable",APP+"-candidate"}
                and spec["replicas"] == 1 and spec["template"]["spec"]["containers"][0]["image"] == image
                and s["observedGeneration"] == meta["generation"]
                and s["updatedReplicas"] == s["readyReplicas"] == s["availableReplicas"] == s["replicas"] == 1
                and s.get("unavailableReplicas", 0) == 0)
    except (KeyError, IndexError, TypeError):
        return False

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="cmd",required=True)
    inv=sub.add_parser("inventory")
    inv.add_argument("--strict",action="store_true")
    for cmd in ("plan","ready"):
        q=sub.add_parser(cmd)
        q.add_argument("--image",required=True)
        if cmd=="plan":
            q.add_argument("--expected",required=True)
    a=p.parse_args()
    if a.cmd=="inventory":
        rows=inventory(yaml.safe_load_all(sys.stdin))
        print(json.dumps(rows,indent=2))
        return int(a.strict and (not rows or any(not r["immutable"] for r in rows)))
    doc=json.load(sys.stdin)
    if a.cmd=="plan":
        print(json.dumps(plan(doc,a.expected,a.image)))
        return 0
    return 0 if ready(doc,a.image) else 1

if __name__=="__main__":
    try:
        sys.exit(main())
    except (KeyError, ValueError, TypeError) as e:
        print("M7 contract refused: "+str(e),file=sys.stderr)
        sys.exit(2)
