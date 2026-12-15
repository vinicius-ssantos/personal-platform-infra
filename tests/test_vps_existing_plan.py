import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "guard", Path(__file__).resolve().parents[1] / "scripts" / "verify-vps-existing-plan.py")
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

def change(actions, **kwargs):
    result = dict(address="terraform_data.existing_vps", type="terraform_data",
                  provider_name="terraform.io/builtin/terraform",
                  mode="managed", change={"actions": actions})
    result.update(kwargs)
    return result

class PlanGuardTest(unittest.TestCase):
    def test_metadata_create_update_noop(self):
        for actions in (["create"], ["update"], ["no-op"]):
            guard.verify({"resource_changes": [change(actions)]})

    def test_reject_destroy_replace(self):
        for actions in (["delete"], ["delete", "create"], ["create", "delete"]):
            with self.assertRaises(ValueError):
                guard.verify({"resource_changes": [change(actions)]})

    def test_reject_cloud(self):
        with self.assertRaises(ValueError):
            guard.verify({"resource_changes": [change(["create"], address="hcloud_server.platform", type="hcloud_server")]})

    def test_reject_provider(self):
        with self.assertRaises(ValueError):
            guard.verify({"resource_changes": [change(["create"], provider_name="example/cloud")]})

    def test_reject_incomplete(self):
        for plan in ({"complete": False}, {"errored": True}, {"deferred_changes": [1]}):
            with self.assertRaises(ValueError):
                guard.verify(plan)

    def test_reject_drift_delete(self):
        with self.assertRaises(ValueError):
            guard.verify({"resource_drift": [change(["delete"])]})

if __name__ == "__main__":
    unittest.main()
