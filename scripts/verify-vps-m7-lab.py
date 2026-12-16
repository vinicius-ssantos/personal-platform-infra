#!/usr/bin/env python3
"""Acceptance for a pre-provisioned, disposable loopback k3d M7 lab ONLY.

Requires three qualified imported digests (A, B, BROKEN), both deployments
initially on A, the dedicated RBAC and fail-closed webhook. Lab admin is
used only for observation and impersonation. Not a production deploy tool.
"""
import argparse
import json
import pathlib
import re
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request

NS = "m7-canary"
ACTOR = "system:serviceaccount:m7-canary:m7-release"
STABLE = "platform-vps-canary-stable"
CANDIDATE = "platform-vps-canary-candidate"
REF = re.compile(r"ghcr\.io/vinicius-ssantos/platform-vps-canary@sha256:[a-f0-9]{64}\Z")


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


class Lab:
    def __init__(self, kubeconfig, refs):
        self.k = ["kubectl", "--kubeconfig", str(kubeconfig)]
        self.refs = refs
        require(len(refs) == 3 and len(set(refs)) == 3 and all(REF.fullmatch(r) for r in refs),
                "three distinct qualified digests required")
        ctx = self.call("config", "current-context").strip()
        require(re.fullmatch(r"k3d-m7-qual-lab-[a-z0-9-]+", ctx), "not a disposable M7 context")
        url = self.call("config", "view", "--minify", "-o", "jsonpath={.clusters[0].cluster.server}").strip()
        require(re.fullmatch(r"https://127\.0\.0\.1:\d+", url), "not a loopback API")
        nodes = json.loads(self.call("get", "nodes", "-o", "json"))["items"]
        require(len(nodes) == 1 and nodes[0]["metadata"]["name"] == ctx+"-server-0", "unexpected node")

    def run(self, *args, timeout=45):
        return subprocess.run(self.k + list(args), capture_output=True, text=True, timeout=timeout)

    def call(self, *args):
        r = self.run(*args)
        require(r.returncode == 0, "kubectl operation failed: "+r.stderr[:400])
        return r.stdout

    def get(self, name):
        return json.loads(self.call("-n", NS, "get", "deployment", name, "-o", "json"))

    def image(self, name):
        return self.get(name)["spec"]["template"]["spec"]["containers"][0]["image"]

    def probe(self, name, rev):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        p = subprocess.Popen(self.k+["-n",NS,"port-forward","deployment/"+name,
                                     f"{port}:8080","--address=127.0.0.1"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(25):
                require(p.poll() is None, "port forward exited")
                try:
                    try:
                        with urllib.request.urlopen(f"http://127.0.0.1:{port}/ready", timeout=1) as r:
                            status, body = r.status, r.read()
                    except urllib.error.HTTPError as r:
                        status, body = r.code, r.read()
                    expected = (503,b"not-ready") if rev=="BROKEN" else (200,f"m7-synthetic-{rev}".encode())
                    require((status,body)==expected,"unexpected HTTP response")
                    print("PASS_HTTP",name,rev,status,flush=True)
                    return
                except OSError:
                    time.sleep(.3)
            raise RuntimeError("HTTP probe timed out")
        finally:
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=5)

    def change(self, old, new, broken=False):
        x = self.get(CANDIDATE)
        m = x["metadata"]
        require(self.image(CANDIDATE)==old, "image drift")
        ops = [{"op":"test","path":"/metadata/uid","value":m["uid"]},
               {"op":"test","path":"/metadata/resourceVersion","value":m["resourceVersion"]},
               {"op":"test","path":"/spec/template/spec/containers/0/name","value":"canary"},
               {"op":"test","path":"/spec/template/spec/containers/0/image","value":old},
               {"op":"replace","path":"/spec/template/spec/containers/0/image","value":new}]
        with tempfile.TemporaryDirectory(prefix="m7-lab-patch-") as t:
            f=pathlib.Path(t)/"patch.json"
            f.write_text(json.dumps(ops))
            args=["--as="+ACTOR,"-n",NS,"patch","deployment",CANDIDATE,"--type=json","--patch-file="+str(f)]
            self.call(*args)
            stale=self.run(*args,"--dry-run=server")
            require(stale.returncode!=0,"stale patch unexpectedly accepted")
            print("PASS_STALE_PATCH_DENIED",flush=True)
        r=self.run("-n",NS,"rollout","status","deployment/"+CANDIDATE,"--timeout=40s",timeout=45)
        if broken:
            require(r.returncode!=0 and re.search("progress deadline|timed out",r.stderr+r.stdout),
                    "expected broken rollout failure not demonstrated")
            print("PASS_BROKEN_ROLLOUT_FAILURE",flush=True)
        else:
            require(r.returncode==0,"healthy rollout failed")
        require(self.image(CANDIDATE)==new,"unexpected candidate image")

    def verify(self):
        a,b,broken=self.refs
        require(self.image(STABLE)==a and self.image(CANDIDATE)==a,"unexpected initial image")
        self.probe(STABLE,"A")
        self.probe(CANDIDATE,"A")
        try:
            self.change(a,b)
            self.probe(CANDIDATE,"B")
            self.probe(STABLE,"A")
            self.change(b,broken,broken=True)
            self.probe(CANDIDATE,"BROKEN")
            self.probe(STABLE,"A")
        finally:
            current=self.image(CANDIDATE)
            if current != a:
                require(current in {b,broken},"unknown image; refusing rollback")
                self.change(current,a)
        self.probe(CANDIDATE,"A")
        self.probe(STABLE,"A")
        require(self.image(STABLE)==a,"stable image changed")
        print("PASS_PUBLISHED_CANARY_FAILURE_ROLLBACK",flush=True)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--kubeconfig",type=pathlib.Path,required=True)
    p.add_argument("--refs",type=pathlib.Path,required=True)
    args=p.parse_args()
    Lab(args.kubeconfig,json.loads(args.refs.read_text())).verify()
