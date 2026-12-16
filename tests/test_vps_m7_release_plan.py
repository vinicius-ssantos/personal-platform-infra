import copy
import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location("release",Path(__file__).resolve().parents[1]/"scripts/vps-m7-release-plan.py")
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.a=m.REPO+"@sha256:"+"a"*64
        self.b=m.REPO+"@sha256:"+"b"*64
        self.d={"apiVersion":"apps/v1","kind":"Deployment","metadata":{"namespace":m.NS,"name":m.APP+"-candidate","uid":"fixture","resourceVersion":"7","generation":3},"spec":{"replicas":1,"template":{"spec":{"automountServiceAccountToken":False,"containers":[{"name":"canary","image":self.a}]}}},"status":{"observedGeneration":3,"updatedReplicas":1,"readyReplicas":1,"availableReplicas":1,"replicas":1}}
    def test_atomic_patch_and_rollback(self):
        patch=m.plan(self.d,self.a,self.b)
        self.assertEqual([x["op"] for x in patch],["test"]*4+["replace"])
        self.assertEqual(patch[-1]["value"],self.b)
        self.assertEqual(patch[1]["value"],"7")
        self.d["spec"]["template"]["spec"]["containers"][0]["image"]=self.b
        self.d["metadata"]["resourceVersion"]="8"
        self.assertEqual(m.plan(self.d,self.b,self.a)[-1]["value"],self.a)
    def test_refuse_mutable(self):
        with self.assertRaises(ValueError): m.plan(self.d,self.a,m.REPO+":main")
    def test_refuse_other_repo(self):
        with self.assertRaises(ValueError): m.plan(self.d,self.a,"ghcr.io/other/app@sha256:"+"b"*64)
    def test_refuse_other_namespace(self):
        self.d["metadata"]["namespace"]="data"
        with self.assertRaises(ValueError): m.plan(self.d,self.a,self.b)
    def test_refuse_drift(self):
        with self.assertRaises(ValueError): m.plan(self.d,self.b,self.a)
    def test_refuse_extra_container(self):
        self.d["spec"]["template"]["spec"]["containers"].append({"name":"other","image":self.a})
        with self.assertRaises(ValueError): m.plan(self.d,self.a,self.b)
    def test_refuse_token_mount(self):
        self.d["spec"]["template"]["spec"]["automountServiceAccountToken"]=True
        with self.assertRaises(ValueError): m.plan(self.d,self.a,self.b)
    def test_ready(self):
        self.assertTrue(m.ready(self.d,self.a))
        self.assertFalse(m.ready(self.d,self.b))
    def test_stale_status(self):
        self.d["status"]["observedGeneration"]=2
        self.assertFalse(m.ready(self.d,self.a))
    def test_unavailable(self):
        self.d["status"]["unavailableReplicas"]=1
        self.assertFalse(m.ready(self.d,self.a))
    def test_inventory(self):
        job={"kind":"CronJob","metadata":{"name":"backup","namespace":"data"},"spec":{"jobTemplate":{"spec":{"template":{"spec":{"containers":[{"name":"backup","image":"busybox:latest"}],"initContainers":[{"name":"init","image":self.b}]}}}}}}
        rows=m.inventory([self.d,job])
        self.assertEqual([r["immutable"] for r in rows],[True,False,True])


quota_spec=importlib.util.spec_from_file_location(
    "quota", Path(__file__).resolve().parents[1]/"scripts/vps-m7-quota-preflight.py")
q=importlib.util.module_from_spec(quota_spec)
quota_spec.loader.exec_module(q)


class QuotaTests(unittest.TestCase):
    def snapshot(self, phase="reserve"):
        donor = copy.deepcopy(q.BEFORE if phase == "reserve" else q.REDUCED)
        quotas = []
        # Synthetic aggregate fixture, not a copy of the live cluster.
        for namespace, name in sorted(q.EXPECTED):
            hard = dict(q.BEFORE)
            hard.update({"requests.cpu": "0", "requests.memory": "0",
                         "limits.cpu": "0", "limits.memory": "0"})
            if namespace == "bff":
                hard = donor
            elif namespace == "data":
                hard.update({"limits.cpu": "2800m", "limits.memory": "8192Mi"})
            quotas.append({"metadata": {"name": name, "namespace": namespace,
                                       "uid": namespace+"-uid", "resourceVersion": "101"},
                           "spec": {"hard": copy.deepcopy(hard)},
                           "status": {"hard": copy.deepcopy(hard),
                                      "used": {k: "0" for k in hard}}})
        return {"quotas": {"items": quotas},
                "namespaces": {"items": [{"metadata": {"name": "bff"}}]},
                "donor_pods": {"items": []}, "donor_controllers": {"items": []}}

    def test_reserve_exact_budget(self):
        result = q.validate(self.snapshot(), "reserve")
        self.assertFalse(result["applied"])
        self.assertEqual(result["final_limits_mcpu"], 3000)
        self.assertEqual(result["final_limits_mib"], 9216)
        self.assertEqual(result["patch"][-1]["value"], q.REDUCED)
        self.assertEqual(result["canary_quota"]["spec"]["hard"], q.CANARY)
        self.assertEqual([x["op"] for x in result["patch"]], ["test"]*3+["replace"])

    def test_restore_only_after_canary_removed(self):
        snap = self.snapshot("restore")
        result = q.validate(snap, "restore")
        self.assertEqual(result["patch"][-1]["value"], q.BEFORE)
        self.assertNotIn("canary_quota", result)
        snap["namespaces"]["items"].append({"metadata": {"name": "m7-canary"}})
        with self.assertRaisesRegex(ValueError, "canary still exists"):
            q.validate(snap, "restore")

    def test_reject_occupied_donor(self):
        for key in ("donor_pods", "donor_controllers"):
            snap = self.snapshot()
            snap[key]["items"].append({"metadata": {"name": "fixture"}})
            with self.assertRaisesRegex(ValueError, "donor is not empty"):
                q.validate(snap, "reserve")

    def test_reject_quota_drift(self):
        snap = self.snapshot()
        snap["quotas"]["items"][0]["status"]["hard"]["limits.cpu"] = "1"
        with self.assertRaisesRegex(ValueError, "status drift"):
            q.validate(snap, "reserve")

    def test_reject_aggregate_drift(self):
        snap = self.snapshot()
        quota = next(x for x in snap["quotas"]["items"] if x["metadata"]["namespace"] == "data")
        for source in (quota["spec"], quota["status"]):
            source["hard"]["limits.cpu"] = "2799m"
        with self.assertRaisesRegex(ValueError, "aggregate"):
            q.validate(snap, "reserve")

    def test_reject_nonzero_usage(self):
        snap = self.snapshot()
        donor = next(x for x in snap["quotas"]["items"] if x["metadata"]["namespace"] == "bff")
        donor["status"]["used"]["pods"] = "1"
        with self.assertRaisesRegex(ValueError, "usage"):
            q.validate(snap, "reserve")

    def test_reject_missing_inventory(self):
        snap = self.snapshot()
        del snap["donor_controllers"]
        with self.assertRaises(KeyError):
            q.validate(snap, "reserve")

    def test_reject_duplicate_quota(self):
        snap = self.snapshot()
        snap["quotas"]["items"].append(copy.deepcopy(snap["quotas"]["items"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate"):
            q.validate(snap, "reserve")
