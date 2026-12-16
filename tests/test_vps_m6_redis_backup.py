import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("redis_backup", Path(__file__).parents[1] /
    "scripts/vps-m6-redis-backup.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
BASE = "appendonly.aof.1.base.rdb"
INCR = "appendonly.aof.1.incr.aof"
MANIFEST = ("file " + BASE + " seq 1 type b\nfile " + INCR + " seq 1 type i\n").encode()


class TestRedisCapture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.directory = self.root / "appendonlydir"
        self.directory.mkdir()
        (self.directory / m.MANIFEST).write_bytes(MANIFEST)
        (self.directory / BASE).write_bytes(b"REDIS0011fixture")
        (self.directory / INCR).write_bytes(b"synthetic append")

    def test_stable_archive_and_manifest(self):
        data = m.snapshot(self.root)
        self.assertEqual(len(data), 3)
        archive = m.common.make_archive(data, m.IMAGE, "fixture", "redis-aof")
        with tarfile.open(fileobj=io.BytesIO(archive)) as t:
            manifest = json.load(t.extractfile("manifest.json"))
            self.assertEqual(manifest["asset"], "redis-aof")
            self.assertEqual(t.extractfile("appendonlydir/" + INCR).read(), b"synthetic append")
        writer = self.root / "writer"
        writer.mkdir(mode=0o700)
        self.assertTrue(m.common.store_local(writer, b"ciphertext", "redis").name.startswith("redis-"))

    def test_empty_increment_allowed(self):
        (self.directory / INCR).write_bytes(b"")
        self.assertEqual(m.snapshot(self.root)["appendonlydir/" + INCR], b"")

    def test_manifest_traversal_duplicates_and_history_refused(self):
        for bad in [MANIFEST.replace(b"appendonly.aof.1.incr.aof", b"../outside"),
                    MANIFEST + MANIFEST.splitlines()[1] + b"\n",
                    MANIFEST.replace(b"type i", b"type h"),
                    MANIFEST.replace(b"seq 1 type i", b"seq 2 type i")]:
            with self.assertRaises(ValueError):
                m.manifest_names(bad)

    def test_symlink_and_extra_file_refused(self):
        (self.directory / INCR).unlink()
        (self.directory / INCR).symlink_to(self.directory / BASE)
        with self.assertRaises(ValueError):
            m.snapshot(self.root)
        (self.directory / INCR).unlink()
        (self.directory / INCR).write_bytes(b"synthetic")
        (self.directory / "rewrite.tmp").write_bytes(b"synthetic")
        with self.assertRaises(ValueError):
            m.snapshot(self.root)

    def test_append_during_capture_refused(self):
        original = m.read_member
        def append_after_read(fd, name, limit, expected):
            result = original(fd, name, limit, expected)
            if name == INCR:
                with (self.directory / INCR).open("ab") as f:
                    f.write(b"concurrent append")
            return result
        with patch.object(m, "read_member", side_effect=append_after_read):
            with self.assertRaises(ValueError):
                m.snapshot(self.root)

    def test_oversize_and_bad_base_refused(self):
        with patch.object(m, "MAX_TOTAL", 16):
            with self.assertRaises(ValueError):
                m.snapshot(self.root)
        (self.directory / BASE).write_bytes(b"bad")
        with self.assertRaises(ValueError):
            m.snapshot(self.root)


    def test_workload_identity_and_drift(self):
        container = {"image": m.IMAGE, "args": m.EXPECTED_ARGS,
                     "volumeMounts": [{"name": "data", "mountPath": "/data"}]}
        fixture = {
            "statefulset": {"metadata": {"uid": "sts"}, "spec": {"replicas": 1,
                "template": {"spec": {"containers": [container]}}}, "status": {"readyReplicas": 1}},
            "pod": {"metadata": {"uid": "pod", "ownerReferences": [{"uid": "sts"}]},
                "spec": {"nodeName": m.common.HOST, "containers": [container],
                    "volumes": [{"name": "data", "persistentVolumeClaim": {"claimName": "redis-data"}}]},
                "status": {"containerStatuses": [{"ready": True, "restartCount": 0, "containerID": "fixture"}]}},
            "pvc": {"metadata": {"uid": "pvc"}, "status": {"phase": "Bound"},
                "spec": {"volumeName": "m5-redis"}},
            "pv": {"metadata": {"uid": "pv"}, "status": {"phase": "Bound"},
                "spec": {"local": {"path": str(m.ROOT)},
                    "claimRef": {"uid": "pvc", "name": "redis-data", "namespace": "data"}}},
        }
        with patch.object(m, "get", side_effect=lambda resource, *a: fixture[resource]):
            self.assertEqual(m.verify_workload(), ("sts", "pod", "pvc", "pv", 0, "fixture"))
            fixture["pv"]["spec"]["local"]["path"] = "/unexpected"
            with self.assertRaises(ValueError):
                m.verify_workload()
            fixture["pv"]["spec"]["local"]["path"] = str(m.ROOT)
            fixture["pod"]["status"]["containerStatuses"][0]["ready"] = False
            with self.assertRaises(ValueError):
                m.verify_workload()

if __name__ == "__main__":
    unittest.main()
