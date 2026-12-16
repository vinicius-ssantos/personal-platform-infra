import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("gate",ROOT/"fixtures/m7-canary/m7_admission.py")
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class TestAdmission(unittest.TestCase):
    def setUp(self):
        self.a="ghcr.io/vinicius-ssantos/platform-vps-canary@sha256:"+"a"*64
        self.b="ghcr.io/vinicius-ssantos/platform-vps-canary@sha256:"+"b"*64
        self.approved={self.a,self.b}
        self.name="platform-vps-canary-candidate"
        obj={"apiVersion":"apps/v1","kind":"Deployment","metadata":{"name":self.name,"namespace":m.NS,"uid":"fixture-uid","resourceVersion":"8","generation":1,"labels":{"app":"fixture"}},"spec":{"replicas":1,"template":{"metadata":{"labels":{"app":"fixture"}},"spec":{"automountServiceAccountToken":False,"containers":[{"name":"canary","image":self.a,"securityContext":{"allowPrivilegeEscalation":False},"resources":{"limits":{"cpu":"50m"}}}]}}},"status":{"readyReplicas":1}}
        new=copy.deepcopy(obj)
        new["metadata"]["generation"]=2
        new["spec"]["template"]["spec"]["containers"][0]["image"]=self.b
        self.req={"uid":"req","operation":"UPDATE","namespace":m.NS,"name":self.name,"kind":{"group":"apps","version":"v1","kind":"Deployment"},"resource":{"group":"apps","version":"v1","resource":"deployments"},"userInfo":{"username":m.ACTOR},"oldObject":obj,"object":new}
    def result(self):
        return m.review({"apiVersion":m.REVIEW,"kind":"AdmissionReview","request":self.req},self.approved)["response"]
    def deny(self):
        self.assertEqual(self.result(),{"uid":"req","allowed":False,"status":{"code":403,"message":"M7 release admission refused"}})
    def test_approved_promotion_and_rollback(self):
        self.assertTrue(self.result()["allowed"])
        self.req["oldObject"],self.req["object"]=self.req["object"],self.req["oldObject"]
        self.assertTrue(self.result()["allowed"])
    def test_uid_preserved(self):
        self.assertEqual(self.result()["uid"],"req")
    def test_empty_allowlist(self):
        self.approved=set()
        self.deny()
    def test_unapproved_digest(self):
        self.req["object"]["spec"]["template"]["spec"]["containers"][0]["image"]=self.b[:-1]+"c"
        self.deny()
    def test_mutable_tag(self):
        self.req["object"]["spec"]["template"]["spec"]["containers"][0]["image"]="ghcr.io/vinicius-ssantos/platform-vps-canary:main"
        self.deny()
    def test_replicas(self):
        self.req["object"]["spec"]["replicas"]=2
        self.deny()
    def test_volume(self):
        self.req["object"]["spec"]["template"]["spec"]["volumes"]=[{"name":"unexpected","emptyDir":{}}]
        self.deny()
    def test_service_account(self):
        self.req["object"]["spec"]["template"]["spec"]["serviceAccountName"]="unexpected"
        self.deny()
    def test_resources(self):
        self.req["object"]["spec"]["template"]["spec"]["containers"][0]["resources"]["limits"]["cpu"]="2"
        self.deny()
    def test_command(self):
        self.req["object"]["spec"]["template"]["spec"]["containers"][0]["command"]=["unexpected"]
        self.deny()
    def test_unknown_future_field(self):
        self.req["object"]["spec"]["template"]["spec"]["futureField"]=True
        self.deny()
    def test_metadata(self):
        self.req["object"]["metadata"]["labels"]["app"]="other"
        self.deny()
    def test_status(self):
        self.req["object"]["status"]["readyReplicas"]=0
        self.deny()
    def test_subresource(self):
        self.req["subResource"]="scale"
        self.deny()
    def test_other_actor(self):
        self.req["userInfo"]["username"]="unexpected"
        self.deny()
    def test_malformed(self):
        del self.req["oldObject"]
        self.deny()
    def test_wrong_namespace(self):
        self.req["namespace"]="data"
        self.deny()
    def test_allowlist_validation(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"approved.json"
            for x in ([],["bad"],{"a":self.a}):
                p.write_text(json.dumps(x))
                with self.assertRaises(ValueError): m.load_approved(p)
            p.write_text(json.dumps([self.a,self.b]))
            self.assertEqual(m.load_approved(p),self.approved)
