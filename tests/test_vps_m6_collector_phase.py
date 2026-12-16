import importlib.util
from pathlib import Path
import unittest
import yaml

spec=importlib.util.spec_from_file_location("phase",Path(__file__).resolve().parents[1]/"scripts/render-vps-m6-collectors.py")
m=importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)

class TestPhase(unittest.TestCase):
    def fixture(self):
        docs=[{"kind":k,"metadata":{"name":n,"namespace":"monitoring"}} for k,n in m.EXCLUDE]
        for name,img in m.IMAGES.items():
            docs.append({"kind":"Deployment","metadata":{"name":name,"namespace":"monitoring"},"spec":{"template":{"spec":{"containers":[{"name":name,"image":img.split("@")[0]}]}}}})
        docs.append({"kind":"Role","metadata":{"name":"alloy-pod-logs","namespace":"data"}})
        docs.append({"kind":"ConfigMap","metadata":{"name":"alloy-config","namespace":"monitoring"},"data":{"config.alloy":'["mcp", "bff", "vos", "monitoring", "edge", "edge-connector", "data"]\n'*2+'prometheus.scrape "alloy" {\n  targets         = prometheus.exporter.self.alloy.targets\n}'}})
        return docs
    def test_exact_phase(self):
        out=m.render(self.fixture())
        self.assertEqual({x["metadata"]["name"]:x["spec"]["template"]["spec"]["containers"][0]["image"] for x in out if x["kind"]=="Deployment"},m.IMAGES)
        self.assertTrue(all(x["metadata"]["namespace"]=="monitoring" for x in out))
        cfg=next(x["data"]["config.alloy"] for x in out if x["kind"]=="ConfigMap")
        self.assertIn('["monitoring"]\n'*2,cfg)
        self.assertIn('targets         = discovery.relabel.m6_self.output',cfg)
        self.assertIn('target_label = "job"',cfg)
        self.assertIn('replacement = "m6-alloy"',cfg)
        self.assertNotIn('job_name = "m6-alloy"',cfg)
        self.assertFalse(any((x["kind"],x["metadata"]["name"]) in m.EXCLUDE for x in out))
    def test_unexpected_kind(self):
        with self.assertRaises(ValueError):
            m.render(self.fixture()+[{"kind":"Secret","metadata":{"name":"unexpected","namespace":"monitoring"}}])
    def test_missing_exclusion(self):
        with self.assertRaises(ValueError):
            m.render(self.fixture()[1:])
    def test_other_namespace(self):
        with self.assertRaises(ValueError):
            m.render(self.fixture()+[{"kind":"Service","metadata":{"name":"unexpected","namespace":"data"}}])
    def test_unexpected_image(self):
        docs=self.fixture()
        next(x for x in docs if x["kind"]=="Deployment" and x["metadata"]["name"]=="alloy")["spec"]["template"]["spec"]["containers"][0]["image"]="unknown:latest"
        with self.assertRaises(ValueError):
            m.render(docs)
