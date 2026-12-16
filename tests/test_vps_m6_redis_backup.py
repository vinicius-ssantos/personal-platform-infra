import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "redis_capture", Path(__file__).resolve().parents[1] / "scripts/vps-m6-redis-backup.py")
redis = importlib.util.module_from_spec(spec)
spec.loader.exec_module(redis)

M = (b"file appendonly.aof.1.base.rdb seq 1 type b\n"
     b"file appendonly.aof.1.incr.aof seq 1 type i\n")
B = "appendonly.aof.1.base.rdb"
I = "appendonly.aof.1.incr.aof"


class TestRedisCapture(unittest.TestCase):
    def fixture(self):
        return {redis.ROOT + redis.MANIFEST: M,
                redis.ROOT + B: b"REDIS0011fixture",
                redis.ROOT + I: b"",
                "/etc/redis-acl/users.acl": b"user default off\n"}

    def test_manifest(self):
        self.assertEqual(redis.parse_manifest(M), [B, I])

    def test_manifest_rejects_traversal_history_duplicate_and_wrong_sequence(self):
        for bad in (M.replace(b"appendonly.aof.1.base.rdb", b"../base.rdb"),
                    M.replace(b"type b", b"type h"), M + M,
                    M.replace(b"seq 1 type i", b"seq 2 type i"),
                    M.splitlines()[0], b""):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                redis.parse_manifest(bad)

    def test_capture_stable_including_empty_increment(self):
        files = self.fixture()
        self.assertEqual(redis.capture(lambda p, n: files[p], lambda: "pod"),
                         {"appendonlydir/" + redis.MANIFEST: M,
                          "appendonlydir/" + B: files[redis.ROOT + B],
                          "appendonlydir/" + I: b"",
                          "config/users.acl": files["/etc/redis-acl/users.acl"]})

    def test_source_change_fails(self):
        files = self.fixture()
        reads = {}
        def read(p, n):
            reads[p] = reads.get(p, 0) + 1
            return b"changed" if p == redis.ROOT + I and reads[p] == 2 else files[p]
        with self.assertRaises(RuntimeError):
            redis.capture(read, lambda: "pod")

    def test_identity_change_fails(self):
        files = self.fixture()
        identities = iter(["one", "two"])
        with self.assertRaises(RuntimeError):
            redis.capture(lambda p, n: files[p], lambda: next(identities))

    def test_bad_rdb_header_fails(self):
        files = self.fixture()
        files[redis.ROOT + B] = b"broken"
        with self.assertRaises(ValueError):
            redis.capture(lambda p, n: files[p], lambda: "pod")

    def test_manifest_archive_asset(self):
        import io, json, tarfile
        data = redis.common.make_archive({"config/users.acl": b"test"}, redis.IMAGE,
                                         "2026-12-16T00:00:00Z", asset="redis-aof")
        with tarfile.open(fileobj=io.BytesIO(data)) as tar:
            manifest = json.load(tar.extractfile("manifest.json"))
        self.assertEqual(manifest["asset"], "redis-aof")
        self.assertEqual(manifest["members"]["config/users.acl"]["bytes"], 4)


if __name__ == "__main__":
    unittest.main()
