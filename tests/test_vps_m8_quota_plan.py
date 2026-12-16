"""M8 quota planning fixtures: never connects to Kubernetes."""
import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    "quota_plan", Path(__file__).resolve().parents[1] / "scripts/vps-m8-quota-plan.py"
)
plan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(plan)


def snapshot(phase="reserve"):
    before = plan.BASE if phase == "reserve" else plan.TARGET
    mem = {"bff": ("512Mi", "1Gi"), "data": ("1Gi", "2Gi"),
           "edge-connector": ("256Mi", "512Mi"), "edge": ("512Mi", "1Gi"),
           "mcp": ("1Gi", "2Gi"), "monitoring": ("768Mi", "1536Mi"),
           "vos": ("512Mi", "1Gi")}
    active = {"data": (300, 700, "512Mi", "1408Mi"),
              "edge": (75, 200, "128Mi", "384Mi"),
              "edge-connector": (50, 100, "64Mi", "192Mi"),
              "monitoring": (125, 700, "352Mi", "1152Mi")}
    data = {"namespaces": {"items": []}, "quotas": {"items": []},
            "custom_controller_review": "no_pending_reconciliation"}
    for (ns, name), (req, lim) in before.items():
        data["namespaces"]["items"].append({"metadata": {"name": ns}})
        hard = {"requests.cpu": f"{req}m" if req else "0",
                "limits.cpu": f"{lim}m" if lim else "0",
                "requests.memory": mem[ns][0], "limits.memory": mem[ns][1],
                "pods": "12", "services.nodeports": "0", "services.loadbalancers": "0"}
        used = {k: "0" for k in hard}
        if ns in active:
            r, l, rm, lm = active[ns]
            used.update({"requests.cpu": f"{r}m", "limits.cpu": f"{l}m",
                         "requests.memory": rm, "limits.memory": lm, "pods": "1"})
        data["quotas"]["items"].append({
            "metadata": {"namespace": ns, "name": name, "uid": "fixture-" + ns,
                         "resourceVersion": "123"},
            "spec": {"hard": hard}, "status": {"hard": copy.deepcopy(hard), "used": used},
        })
    for ns in plan.DORMANT | {"mcp"}:
        data[ns + "_pods"] = {"items": []}
        data[ns + "_controllers"] = {"items": []}
    return data


def quota(data, ns):
    return next(q for q in data["quotas"]["items"] if q["metadata"]["namespace"] == ns)


class QuotaPlanTests(unittest.TestCase):
    def test_reserve_is_ordered_and_not_applied(self):
        data = snapshot()
        original = copy.deepcopy(data)
        result = plan.validate(data, "reserve")
        self.assertFalse(result["applied"])
        self.assertFalse(result["promotion_allowed"])
        self.assertEqual(result["candidate_mcp_mcpu"], 1000)
        self.assertEqual(result["final_limits_mcpu"], 3000)
        self.assertEqual(result["final_limits_mib"], 9216)
        self.assertEqual(len(result["patches"]), 6)
        self.assertEqual(result["patches"][-1]["namespace"], "mcp")
        self.assertEqual(data, original)
        for change in result["patches"]:
            p = change["patch"]
            self.assertEqual([x["op"] for x in p], ["test", "test", "test", "replace"])
            for k in p[2]["value"]:
                if k not in {"requests.cpu", "limits.cpu"}:
                    self.assertEqual(p[2]["value"][k], p[3]["value"][k])

    def test_restore_shrinks_mcp_first(self):
        result = plan.validate(snapshot("restore"), "restore")
        self.assertEqual(result["patches"][0]["namespace"], "mcp")
        self.assertEqual(result["candidate_mcp_mcpu"], 200)
        self.assertFalse(result["promotion_allowed"])

    def test_active_headroom_drift(self):
        data = snapshot()
        quota(data, "data")["status"]["used"]["limits.cpu"] = "701m"
        with self.assertRaisesRegex(ValueError, "headroom"):
            plan.validate(data, "reserve")

    def test_active_usage_above_target(self):
        data = snapshot()
        quota(data, "monitoring")["status"]["used"]["limits.cpu"] = "900m"
        with self.assertRaisesRegex(ValueError, "below declared usage"):
            plan.validate(data, "reserve")

    def test_dormant_controller(self):
        data = snapshot()
        data["vos_controllers"]["items"].append({"kind": "Deployment"})
        with self.assertRaisesRegex(ValueError, "controllers"):
            plan.validate(data, "reserve")

    def test_custom_reconciler_unknown(self):
        data = snapshot()
        data.pop("custom_controller_review")
        with self.assertRaisesRegex(ValueError, "reconciler"):
            plan.validate(data, "reserve")

    def test_mcp_not_drained(self):
        data = snapshot("restore")
        data["mcp_pods"]["items"].append({"kind": "Pod"})
        with self.assertRaisesRegex(ValueError, "pods"):
            plan.validate(data, "restore")

    def test_dormant_quota_used(self):
        data = snapshot()
        quota(data, "bff")["status"]["used"]["pods"] = "1"
        with self.assertRaisesRegex(ValueError, "not empty"):
            plan.validate(data, "reserve")

    def test_canary_exists(self):
        data = snapshot()
        data["namespaces"]["items"].append({"metadata": {"name": "m7-canary"}})
        with self.assertRaisesRegex(ValueError, "another reservation"):
            plan.validate(data, "reserve")

    def test_missing_resource_version(self):
        data = snapshot()
        quota(data, "mcp")["metadata"].pop("resourceVersion")
        with self.assertRaisesRegex(ValueError, "concurrency"):
            plan.validate(data, "reserve")

    def test_status_drift(self):
        data = snapshot()
        quota(data, "mcp")["status"]["hard"]["limits.cpu"] = "300m"
        with self.assertRaisesRegex(ValueError, "status drift"):
            plan.validate(data, "reserve")

    def test_unexpected_quota(self):
        data = snapshot()
        data["quotas"]["items"].append(copy.deepcopy(data["quotas"]["items"][0]))
        with self.assertRaisesRegex(ValueError, "duplicate quota"):
            plan.validate(data, "reserve")

    def test_public_service_quota(self):
        data = snapshot()
        q = quota(data, "mcp")
        q["spec"]["hard"]["services.nodeports"] = "1"
        q["status"]["hard"]["services.nodeports"] = "1"
        with self.assertRaisesRegex(ValueError, "public service"):
            plan.validate(data, "reserve")

    def test_memory_budget_drift(self):
        data = snapshot()
        q = quota(data, "mcp")
        q["spec"]["hard"]["limits.memory"] = "3Gi"
        q["status"]["hard"]["limits.memory"] = "3Gi"
        with self.assertRaisesRegex(ValueError, "aggregate memory"):
            plan.validate(data, "reserve")

    def test_cpu_quota_drift(self):
        data = snapshot()
        q = quota(data, "mcp")
        q["spec"]["hard"]["limits.cpu"] = "300m"
        q["status"]["hard"]["limits.cpu"] = "300m"
        with self.assertRaisesRegex(ValueError, "CPU quota drift"):
            plan.validate(data, "reserve")


if __name__ == "__main__":
    unittest.main()
