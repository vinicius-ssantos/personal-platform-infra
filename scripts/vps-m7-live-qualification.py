#!/usr/bin/env python3
"""Live, synthetic M7 VPS acceptance using a short-lived ServiceAccount token.

Run as the restricted VPS operator after applying k8s/bootstrap/vps-m7-canary.
The token and kubeconfig exist only in /dev/shm and are removed on exit.
"""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

NS = "m7-canary"
APP = "platform-vps-canary"
REPO = "ghcr.io/vinicius-ssantos/platform-vps-canary"
IMAGES = {
    "A": REPO + "@sha256:fa31ebcc6c7f6555c8152cb9377b407f8af9dae242e6e6d6fbb8969e0e347594",
    "B": REPO + "@sha256:0ecea189b7df8160b8824362c1375441366efb2def4310e082be4311cff87367",
    "BROKEN": REPO + "@sha256:142655cc620d4fa699b7dc847d632731a5d3ccff46bcc53f6c429b0401686c7c",
}
K = ["sudo", "-n", "k3s", "kubectl"]


def run(args, *, token=False, check=True, timeout=60, capture=True):
    cmd = K + ( ["--kubeconfig", str(KCFG)] if token else [] ) + args
    return subprocess.run(cmd, check=check, timeout=timeout, text=True,
                          stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                          stderr=subprocess.PIPE if capture else subprocess.DEVNULL,
                          env=TOKEN_ENV if token else None)


def obj(args):
    return json.loads(run(args + ["-o", "json"]).stdout)


def check(condition, name):
    if not condition:
        raise RuntimeError("FAIL_M7_" + name)
    print("PASS_M7_" + name, flush=True)


def image_patch(deployment, desired):
    meta = deployment["metadata"]
    current = deployment["spec"]["template"]["spec"]["containers"][0]["image"]
    patch = [
        {"op": "test", "path": "/metadata/uid", "value": meta["uid"]},
        {"op": "test", "path": "/metadata/resourceVersion", "value": meta["resourceVersion"]},
        {"op": "test", "path": "/spec/template/spec/containers/0/name", "value": "canary"},
        {"op": "test", "path": "/spec/template/spec/containers/0/image", "value": current},
        {"op": "replace", "path": "/spec/template/spec/containers/0/image", "value": desired},
    ]
    return json.dumps(patch, separators=(",", ":"))


def patch_image(desired, *, token=True, patch=None):
    args = ["patch", "deployment/" + APP + "-candidate", "-n", NS,
            "--type=json", "-p", patch or image_patch(obj(["get", "deployment/" + APP + "-candidate", "-n", NS]), desired)]
    return run(args, token=token, check=False)


def wait_ready(name, expected, timeout=60):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        d = obj(["get", "deployment/" + APP + "-" + name, "-n", NS])
        s = d.get("status", {})
        image = d["spec"]["template"]["spec"]["containers"][0]["image"]
        if (image == expected and s.get("observedGeneration") == d["metadata"]["generation"]
                and s.get("readyReplicas") == s.get("updatedReplicas") == 1
                and s.get("availableReplicas") == 1):
            return d
        time.sleep(2)
    raise RuntimeError("FAIL_M7_rollout_" + name)


def probe(name, expected_code):
    selector = "app.kubernetes.io/name=" + APP + "-" + name
    pods = obj(["get", "pods", "-n", NS, "-l", selector])
    pod = next((p for p in pods["items"] if p["status"].get("phase") == "Running"), None)
    if pod is None:
        raise RuntimeError("FAIL_M7_probe_pod_" + name)
    command = K + ["port-forward", "-n", NS, "pod/" + pod["metadata"]["name"], "18080:8080"]
    proc = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        code = None
        for _ in range(30):
            try:
                with urllib.request.urlopen("http://127.0.0.1:18080/ready", timeout=1) as response:
                    code = response.status
                break
            except urllib.error.HTTPError as e:
                code = e.code
                break
            except (urllib.error.URLError, TimeoutError):
                if proc.poll() is not None:
                    break
                time.sleep(0.25)
        check(code == expected_code, "probe_" + name + "_http_" + str(expected_code))
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()


TOKEN_ENV = dict(os.environ)
KCFG = None


def main():
    global KCFG, TOKEN_ENV
    token = run(["create", "token", "m7-release", "-n", NS, "--duration=10m"]).stdout.strip()
    if not token or "\n" in token:
        raise RuntimeError("FAIL_M7_token_request")
    cfg = json.loads(run(["config", "view", "--raw", "--minify", "-o", "json"]).stdout)
    user = cfg["users"][0]["user"]
    user.pop("client-certificate-data", None)
    user.pop("client-key-data", None)
    user["token"] = token
    d = Path(tempfile.mkdtemp(prefix="m7-release-", dir="/dev/shm"))
    os.chmod(d, 0o700)
    KCFG = d / "config.json"
    KCFG.write_text(json.dumps(cfg), encoding="utf-8")
    os.chmod(KCFG, 0o600)
    token = ""  # Do not retain the credential after writing the tmpfs kubeconfig.
    TOKEN_ENV = dict(os.environ, KUBECONFIG=str(KCFG))
    try:
        candidate = obj(["get", "deployment/" + APP + "-candidate", "-n", NS])
        check(candidate["spec"]["template"]["spec"]["containers"][0]["image"] == IMAGES["A"], "baseline_candidate_A")
        check(obj(["get", "deployment/" + APP + "-stable", "-n", NS])["spec"]["template"]["spec"]["containers"][0]["image"] == IMAGES["A"], "baseline_stable_A")
        authenticated = json.loads(run(["get", "deployment/" + APP + "-candidate", "-n", NS, "-o", "json"], token=True).stdout)
        check(authenticated["metadata"]["uid"] == candidate["metadata"]["uid"], "short_lived_token_get")

        for verb, resource, allowed in [
            ("get", "deployments.apps/" + APP + "-candidate", "yes"),
            ("patch", "deployments.apps/" + APP + "-stable", "yes"),
            ("get", "secrets", "no"), ("list", "pods", "no"),
            ("create", "deployments.apps", "no"),
            ("patch", "deployments.apps/unrelated", "no"),
        ]:
            result = run(["auth", "can-i", verb, resource, "-n", NS], token=True, check=False).stdout.strip()
            check(result == allowed, "rbac_" + verb + "_" + resource.replace("/", "_"))

        # A webhook outage must reject an otherwise valid, digest-only update.
        run(["scale", "deployment/m7-admission", "-n", NS, "--replicas=0"], capture=False)
        outage = patch_image(IMAGES["B"])
        run(["scale", "deployment/m7-admission", "-n", NS, "--replicas=1"], capture=False)
        run(["rollout", "status", "deployment/m7-admission", "-n", NS, "--timeout=60s"], capture=False)
        check(outage.returncode != 0 and "failed calling webhook" in outage.stderr.lower(), "webhook_outage_fail_closed")

        stale_patch = image_patch(candidate, IMAGES["B"])
        positive = patch_image(IMAGES["B"], patch=stale_patch)
        check(positive.returncode == 0, "admit_approved_digest_B")
        wait_ready("candidate", IMAGES["B"])
        probe("candidate", 200)
        probe("stable", 200)

        field_change = run(["patch", "deployment/" + APP + "-candidate", "-n", NS,
                            "--type=merge", "-p", '{"metadata":{"annotations":{"m7.invalid-change":"blocked"}}}'],
                           token=True, check=False)
        check(field_change.returncode != 0, "deny_non_image_change")
        unknown = REPO + "@sha256:" + ("0" * 64)
        denied = patch_image(unknown)
        check(denied.returncode != 0, "deny_unapproved_digest")
        candidate_b = obj(["get", "deployment/" + APP + "-candidate", "-n", NS])
        stale = run(["patch", "deployment/" + APP + "-candidate", "-n", NS,
                     "--type=json", "-p", stale_patch], token=True, check=False)
        check(stale.returncode != 0, "deny_stale_cas")

        broken = patch_image(IMAGES["BROKEN"])
        check(broken.returncode == 0, "admit_broken_drill_digest")
        wait_end = time.monotonic() + 30
        while time.monotonic() < wait_end:
            p = probe_once("candidate")
            if p == 503:
                break
            time.sleep(1)
        check(p == 503, "broken_readiness_503")
        rollout = run(["rollout", "status", "deployment/" + APP + "-candidate", "-n", NS, "--timeout=8s"],
                      check=False, capture=False)
        check(rollout.returncode != 0, "broken_rollout_detected")
        probe("stable", 200)

        rolled_back = patch_image(IMAGES["A"])
        check(rolled_back.returncode == 0, "rollback_image_A")
        wait_ready("candidate", IMAGES["A"])
        probe("candidate", 200)
        probe("stable", 200)
        check(obj(["get", "deployment/" + APP + "-stable", "-n", NS])["spec"]["template"]["spec"]["containers"][0]["image"] == IMAGES["A"], "stable_unchanged_A")
    finally:
        import shutil
        shutil.rmtree(d, ignore_errors=True)
    print("PASS_M7_LIVE_CANARY_ROLLBACK")


def probe_once(name):
    selector = "app.kubernetes.io/name=" + APP + "-" + name
    pods = obj(["get", "pods", "-n", NS, "-l", selector])
    pod = next((p for p in pods["items"] if p["status"].get("phase") == "Running"), None)
    if pod is None:
        return None
    proc = subprocess.Popen(K + ["port-forward", "-n", NS, "pod/" + pod["metadata"]["name"], "18080:8080"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(20):
            try:
                with urllib.request.urlopen("http://127.0.0.1:18080/ready", timeout=1) as response:
                    return response.status
            except urllib.error.HTTPError as e:
                return e.code
            except (urllib.error.URLError, TimeoutError):
                if proc.poll() is not None:
                    return None
                time.sleep(0.2)
        return None
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()


if __name__ == "__main__":
    main()
