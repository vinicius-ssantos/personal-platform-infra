import contextlib
import hashlib
import importlib.util
import io
import tempfile
from pathlib import Path
import unittest

path = Path(__file__).resolve().parents[1] / 'scripts/vps-m6-recovery-transfer.py'
spec = importlib.util.spec_from_file_location('recovery_transfer', path)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class Client:
    def __init__(self):
        self.objects = {}
        self.corrupt = False

    def put_object(self, **kwargs):
        assert kwargs['IfNoneMatch'] == '*'
        if kwargs['Key'] in self.objects:
            raise RuntimeError('precondition failed')
        self.objects[kwargs['Key']] = kwargs

    def get_object(self, **kwargs):
        item = self.objects[kwargs['Key']]
        data = b'bad' if self.corrupt else item['Body']
        return {'Body': io.BytesIO(data), 'Metadata': item['Metadata'],
                'ContentLength': len(item['Body'])}

    def list_objects_v2(self, **kwargs):
        return {'IsTruncated': False, 'Contents': []}


class TransferTests(unittest.TestCase):
    def test_uncertain_put_reconciles_exact_object(self):
        class UncertainClient(Client):
            def put_object(self, **kwargs):
                super().put_object(**kwargs)
                raise TimeoutError('simulated timeout')
        client = UncertainClient()
        data = b'synthetic'
        key, digest = module.transfer(client, 'test-bucket', data, hashlib.sha256(data).hexdigest(),
                                      lambda *args: None, contextlib.nullcontext())
        self.assertEqual(key, next(iter(client.objects)))
        self.assertEqual(digest, hashlib.sha256(data).hexdigest())

    @unittest.skipIf(__import__('os').name == 'nt', 'POSIX lock required')
    def test_real_local_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            client = Client()
            data = b'synthetic'
            key, _ = module.transfer_with_local_lock(client, 'test-bucket', data,
                                                      hashlib.sha256(data).hexdigest(), directory)
            self.assertIn(key, client.objects)
            self.assertTrue((Path(directory) / 'r2-writer.lock').is_file())

    def test_lock_covers_budget_and_io(self):
        active = []
        @contextlib.contextmanager
        def lock():
            active.append(True)
            try:
                yield
            finally:
                active.pop()
        class LockedClient(Client):
            def put_object(self, **kwargs):
                assert active
                super().put_object(**kwargs)
            def get_object(self, **kwargs):
                assert active
                return super().get_object(**kwargs)
        def budget(*args):
            assert active
        data = b'synthetic'
        module.transfer(LockedClient(), 'test-bucket', data, hashlib.sha256(data).hexdigest(), budget, lock())
        self.assertEqual(active, [])

    def test_round_trip_and_refusals(self):
        client = Client()
        data = b'synthetic ciphertext'
        digest = hashlib.sha256(data).hexdigest()
        key, result = module.transfer(client, 'test-bucket', data, digest, lambda *args: None, contextlib.nullcontext())
        self.assertTrue(key.startswith('vps-m6/recovery/'))
        self.assertEqual(result, digest)
        with self.assertRaises(ValueError):
            module.transfer(client, 'test-bucket', data, '0' * 64, lambda *args: None, contextlib.nullcontext())
        self.assertEqual(len(client.objects), 1)
        def reject_budget(*args):
            raise RuntimeError('budget exceeded')
        with self.assertRaisesRegex(RuntimeError, 'budget exceeded'):
            module.transfer(client, 'test-bucket', data, digest, reject_budget, contextlib.nullcontext())
        self.assertEqual(len(client.objects), 1)
        client.corrupt = True
        with self.assertRaises(RuntimeError):
            module.transfer(client, 'test-bucket', data, digest, lambda *args: None, contextlib.nullcontext())


if __name__ == '__main__':
    unittest.main()
