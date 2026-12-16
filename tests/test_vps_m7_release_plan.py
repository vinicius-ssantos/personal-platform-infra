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
