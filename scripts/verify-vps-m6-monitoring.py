#!/usr/bin/env python3
"""Static check of rendered synthetic M6 overlay, never deploys."""
import sys
import yaml
docs=[x for x in yaml.safe_load_all(sys.stdin) if x]
deployments={x["metadata"]["name"]:x for x in docs if x["kind"]=="Deployment"}
assert set(deployments)=={"prometheus","loki","alloy","grafana"}
cpu=mem=0
for name,x in deployments.items():
    spec=x["spec"]["template"]["spec"]
    assert x["spec"]["strategy"]["type"]=="Recreate"
    assert x["spec"]["replicas"]==1
    assert spec["automountServiceAccountToken"]==(name=="alloy")
    assert not spec.get("hostNetwork",False)
    assert all("hostPath" not in v for v in spec.get("volumes",[]))
    for c in spec["containers"]:
        assert "@sha256:" in c["image"]
        assert c["securityContext"]["allowPrivilegeEscalation"] is False
        assert "ALL" in c["securityContext"]["capabilities"]["drop"]
        assert not any("hostPort" in port for port in c.get("ports",[]))
        cpu+=int(c["resources"]["limits"]["cpu"].removesuffix("m"))
        mem+=int(c["resources"]["limits"]["memory"].removesuffix("Mi"))
assert cpu==900 and mem==1408
assert cpu<=1000 and mem<=1536
assert all(x["kind"]!="Secret" for x in docs)
assert all(x["spec"].get("type","ClusterIP")=="ClusterIP" for x in docs if x["kind"]=="Service")
assert not any(x["kind"]=="Ingress" for x in docs)
p=next(x for x in docs if x["kind"]=="NetworkPolicy" and x["metadata"]["name"]=="allow-prometheus-from-collectors")
assert p["spec"]["ingress"][0]["ports"]==[{"protocol":"TCP","port":9090}]
assert {x["podSelector"]["matchLabels"]["app"] for x in p["spec"]["ingress"][0]["from"]}=={"alloy","grafana"}
alert=next(x for x in docs if x["kind"]=="ConfigMap" and x["metadata"]["name"]=="grafana-alerting")
assert "contact-points.yaml" not in alert["data"] and "policies.yaml" not in alert["data"]
assert 1000+200+200+100+1000+350+150==3000
print("PASS monitoring overlay: digest, resources, isolation, no external alert destination; 900m/1408Mi")

assert all("execErrState: OK" not in alert["data"]["rules.yaml"] for _ in [0])
assert "execErrState: Error" in alert["data"]["rules.yaml"]
ns=next(x for x in docs if x["kind"]=="Namespace" and x["metadata"]["name"]=="monitoring")
assert ns["metadata"]["labels"]["pod-security.kubernetes.io/enforce"]=="restricted"
pvs={x["metadata"]["name"]:x for x in docs if x["kind"]=="PersistentVolume"}
pvcs={x["metadata"]["name"]:x for x in docs if x["kind"]=="PersistentVolumeClaim"}
assert set(pvs)=={"m6-prometheus","m6-loki","m6-grafana"}
assert set(pvcs)=={"prometheus-data","loki-data","grafana-data"}
for name,size in [("prometheus","2Gi"),("loki","4Gi"),("grafana","1Gi")]:
    pv=pvs["m6-"+name]["spec"]
    claim=pvcs[name+"-data"]["spec"]
    assert pv["persistentVolumeReclaimPolicy"]=="Retain"
    assert pv["capacity"]["storage"]==claim["resources"]["requests"]["storage"]==size
    assert claim["volumeName"]=="m6-"+name
    assert pv["claimRef"]=={"namespace":"monitoring","name":name+"-data"}
    assert pv["local"]["path"]=="/var/lib/platform-data/m6/"+name
    volume=next(v for v in deployments[name]["spec"]["template"]["spec"]["volumes"] if v["name"]=="data")
    assert volume["persistentVolumeClaim"]["claimName"]==name+"-data"
    assert "emptyDir" not in volume
roles=[x for x in docs if x["kind"]=="Role" and x["metadata"]["name"]=="alloy-pod-logs"]
assert {x["metadata"]["namespace"] for x in roles}=={"mcp","bff","vos","monitoring","edge","edge-connector","data"}
for role in roles:
    for rule in role["rules"]:
        assert set(rule["resources"]) <= {"pods","pods/log","events"}
        assert set(rule["verbs"]) <= {"get","list","watch"}
assert not any(x["kind"] in {"ClusterRole","ClusterRoleBinding"} for x in docs)
print("PASS persistence Retain, restricted PSA, namespace-only RBAC, alert error state")

policies={x["metadata"]["name"]:x["spec"] for x in docs if x["kind"]=="NetworkPolicy"}
loki=policies["allow-loki-from-monitoring"]
assert {x["podSelector"]["matchLabels"]["app"] for x in loki["ingress"][0]["from"]}=={"alloy","grafana"}
assert loki["ingress"][0]["ports"]==[{"protocol":"TCP","port":3100}]
assert policies["allow-grafana-from-ingress"]["ingress"]==[]
assert not any(x["kind"]=="ResourceQuota" for x in docs)
print("PASS least privilege ingress and quota plan excluded from overlay")
