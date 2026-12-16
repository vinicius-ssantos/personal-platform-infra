import copy
import importlib.util
import pathlib
import unittest

P = pathlib.Path(__file__).resolve().parents[1] / "scripts/verify-vps-m6-quota.py"
S = importlib.util.spec_from_file_location("quota", P)
M = importlib.util.module_from_spec(S)
S.loader.exec_module(M)

class QuotaTest(unittest.TestCase):
    def setUp(self):
        self.desired=M.read_yaml("quota-plan.yaml")
        self.rollback=M.read_yaml("quota-rollback.yaml")
        self.live={"items":[]}
        for (ns,name), hard in self.rollback.items():
            self.live["items"].append({"metadata":{"namespace":ns,"name":name},"spec":{"hard":hard.copy()},"status":{"hard":hard.copy(),"used":{k:"0" for k in hard}}})
        for ns,name,cpu,mem in [("data","data-budget","1","2Gi"),("edge","edge-budget","350m","1Gi"),("edge-connector","connector-budget","150m","512Mi")]:
            hard={"limits.cpu":cpu,"limits.memory":mem,"requests.cpu":"50m","requests.memory":"64Mi","services.nodeports":"0","services.loadbalancers":"0"}
            self.live["items"].append({"metadata":{"namespace":ns,"name":name},"spec":{"hard":hard},"status":{"hard":hard,"used":{}}})
    def test_valid(self):
        M.verify(self.live,self.desired,self.rollback)
    def test_nonempty(self):
        self.live["items"][0]["status"]["used"]["pods"]="1"
        with self.assertRaises(ValueError): M.verify(self.live,self.desired,self.rollback)
    def test_drift(self):
        self.live["items"][0]["spec"]["hard"]["limits.cpu"]="300m"
        with self.assertRaises(ValueError): M.verify(self.live,self.desired,self.rollback)
    def test_excess_cpu(self):
        self.desired[("monitoring","platform-budget")]["limits.cpu"]="2"
        with self.assertRaises(ValueError): M.verify(self.live,self.desired,self.rollback)
    def test_public_service(self):
        self.desired[("monitoring","platform-budget")]["services.nodeports"]="1"
        with self.assertRaises(ValueError): M.verify(self.live,self.desired,self.rollback)
    def test_unexpected_quota(self):
        self.live["items"].append(copy.deepcopy(self.live["items"][0]))
        self.live["items"][-1]["metadata"]["name"]="unknown"
        with self.assertRaises(ValueError): M.verify(self.live,self.desired,self.rollback)

if __name__ == "__main__":
    unittest.main()
