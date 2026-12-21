import importlib.util
import pathlib
import sys
import unittest
from dataclasses import replace
from datetime import datetime, timedelta, timezone

path = pathlib.Path(__file__).resolve().parents[1] / 'scripts' / 'm8-failback-guard-fixture.py'
spec = importlib.util.spec_from_file_location('m8_failback_fixture', path)
module = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = module
spec.loader.exec_module(module)


class GuardFixtureTest(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.evidence = module.Evidence('issuer-a', 'resource-a', 'client-a', self.now, True, True)
        self.route = module.MemoryRoute('m8', 4)
        self.args = dict(issuer='issuer-a', resource='resource-a', client='client-a',
                         destination='legacy', expected_destination='m8', expected_version=4, now=self.now)

    def test_positive(self):
        self.assertTrue(module.switch(self.route, self.evidence, **self.args))
        self.assertEqual((self.route.destination, self.route.version, self.route.writes), ('legacy', 5, 1))

    def test_failure_never_writes(self):
        for evidence in (None, replace(self.evidence, issuer='other'),
                         replace(self.evidence, resource='other'), replace(self.evidence, client='other'),
                         replace(self.evidence, status_ready=False), replace(self.evidence, read_succeeded=False),
                         replace(self.evidence, checked_at=self.now - timedelta(minutes=16)),
                         replace(self.evidence, checked_at=self.now + timedelta(seconds=1)),
                         replace(self.evidence, checked_at=self.now.replace(tzinfo=None))):
            with self.subTest(evidence=evidence):
                self.assertFalse(module.switch(self.route, evidence, **self.args))
                self.assertEqual((self.route.destination, self.route.version, self.route.writes), ('m8', 4, 0))

    def test_concurrent_change_blocks(self):
        self.route.version = 5
        self.assertFalse(module.switch(self.route, self.evidence, **self.args))
        self.assertEqual(self.route.writes, 0)

    def test_changed_route_and_invalid_target_block(self):
        for changes in ({'expected_destination': 'other'}, {'destination': 'm8'},
                        {'destination': ''}, {'expected_version': -1}, {'expected_version': True}):
            with self.subTest(changes=changes):
                self.assertFalse(module.switch(self.route, self.evidence, **(self.args | changes)))
                self.assertEqual((self.route.destination, self.route.version, self.route.writes), ('m8', 4, 0))

    def test_fixture_cannot_call_an_external_route_adapter(self):
        class FakeProvider:
            writes = 0

            def compare_and_swap(self, *args):
                self.writes += 1
                return True

        provider = FakeProvider()
        self.assertFalse(module.switch(provider, self.evidence, **self.args))
        self.assertEqual(provider.writes, 0)


if __name__ == '__main__':
    unittest.main()
