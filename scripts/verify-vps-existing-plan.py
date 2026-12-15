"""Reject any plan that would mutate cloud resources or delete metadata."""
import json
import sys

ADDRESS = "terraform_data.existing_vps"

def verify(plan):
    if plan.get("errored") or plan.get("complete") is False:
        raise ValueError("Incomplete or errored plan")
    for key in ("resource_changes", "resource_drift"):
        changes = plan.get(key, [])
        if not isinstance(changes, list):
            raise ValueError("Invalid change list")
        for item in changes:
            if (item.get("address") != ADDRESS
                    or item.get("type") != "terraform_data"
                    or item.get("provider_name") != "terraform.io/builtin/terraform"
                    or item.get("mode") != "managed"
                    or item.get("change", {}).get("actions") not in
                    (["create"], ["update"], ["no-op"])):
                raise ValueError("Unexpected or destructive resource change")
    if plan.get("deferred_changes"):
        raise ValueError("Deferred changes are not allowed")

if __name__ == "__main__":
    try:
        verify(json.load(sys.stdin))
    except (ValueError, KeyError, TypeError) as exc:
        print(f"REJECTED: {exc}", file=sys.stderr)
        sys.exit(1)
    print("PASS: existing VPS metadata only; no cloud lifecycle change")
