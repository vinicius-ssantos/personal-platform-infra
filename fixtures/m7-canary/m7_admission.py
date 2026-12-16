#!/usr/bin/env python3
"""M7 admission engine; only a qualified image may change on a lab Deployment."""
import copy
import json
import re
from pathlib import Path

NS = "m7-canary"
ACTOR = "system:serviceaccount:m7-canary:m7-release"
NAMES = {"platform-vps-canary-stable", "platform-vps-canary-candidate"}
IMAGE = re.compile(r"ghcr\.io/vinicius-ssantos/platform-vps-canary@sha256:[0-9a-f]{64}\Z")
REVIEW = "admission.k8s.io/v1"

def load_approved(path):
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, list) or not raw or len(raw) > 16 or any(
            not isinstance(x, str) or not IMAGE.fullmatch(x) for x in raw):
        raise ValueError("explicit qualified digests required")
    return frozenset(raw)

def normalize(obj):
    result = copy.deepcopy(obj)
    meta = result["metadata"]
    # API-managed metadata can be updated by server-side bookkeeping.
    # All user-controlled labels, annotations, owners, finalizers, spec, status
    # and all present/future fields stay in the structural comparison.
    for field in ("generation", "managedFields"):
        meta.pop(field, None)
    c = result["spec"]["template"]["spec"]["containers"]
    if len(c) != 1 or c[0]["name"] != "canary":
        raise ValueError("unexpected container topology")
    image = c[0].pop("image")
    return result, image

def validate(request, approved):
    if not approved:
        raise ValueError("no qualified image")
    if (request["operation"] != "UPDATE" or request["namespace"] != NS
            or request["name"] not in NAMES or request.get("subResource", "")
            or request["userInfo"]["username"] != ACTOR
            or request["resource"] != {"group":"apps","version":"v1","resource":"deployments"}
            or request["kind"] != {"group":"apps","version":"v1","kind":"Deployment"}):
        raise ValueError("unexpected admission scope")
    old, new = request["oldObject"], request["object"]
    for x in (old, new):
        m = x["metadata"]
        if (x["apiVersion"] != "apps/v1" or x["kind"] != "Deployment"
                or m["namespace"] != NS or m["name"] != request["name"]
                or not m.get("uid") or not m.get("resourceVersion")
                or m.get("deletionTimestamp") or x["spec"]["replicas"] != 1):
            raise ValueError("unexpected resource identity or lifecycle")
        pod = x["spec"]["template"]["spec"]
        if (pod.get("automountServiceAccountToken") is not False or pod.get("hostNetwork")
                or pod.get("hostPID") or pod.get("hostIPC") or pod.get("initContainers")
                or pod.get("ephemeralContainers")):
            raise ValueError("unexpected pod topology")
    a, old_image = normalize(old)
    b, new_image = normalize(new)
    if a != b:
        raise ValueError("only the named container image may change")
    if any(not isinstance(i,str) or not IMAGE.fullmatch(i) or i not in approved
           for i in (old_image,new_image)):
        raise ValueError("image not qualified")
    return True

def review(document, approved):
    # Invalid envelopes fail HTTP rather than answering with an invented UID.
    if document.get("apiVersion") != REVIEW or document.get("kind") != "AdmissionReview":
        raise ValueError("invalid admission envelope")
    req = document["request"]
    uid = req["uid"]
    if not isinstance(uid,str) or not uid:
        raise ValueError("invalid admission UID")
    try:
        validate(req,approved)
        response = {"uid":uid,"allowed":True}
    except (KeyError,IndexError,TypeError,ValueError):
        response = {"uid":uid,"allowed":False,"status":{"code":403,
                    "message":"M7 release admission refused"}}
    return {"apiVersion":REVIEW,"kind":"AdmissionReview","response":response}
