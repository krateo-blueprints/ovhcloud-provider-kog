#!/usr/bin/env python3
"""Runs the jq programs of the rendered RestDefinitions on answers in OVHcloud's shape. Needs jq and PyYAML.

Usage: hack/test-transforms.py <rendered-chart.yaml>
The answers are written from OVHcloud's document, not recorded: replace them with real ones after the first real run.
"""
import json, subprocess, sys

import yaml

rds = {d["spec"]["resource"]["kind"]: {v["action"]: v for v in d["spec"]["resource"]["verbsDescription"]}
       for d in yaml.safe_load_all(open(sys.argv[1])) if d and d["kind"] == "RestDefinition"}
bad = 0


def check(name, kind, verb, way, given, want):
    global bad
    r = subprocess.run(["jq", "-c", rds[kind][verb][way]["inline"]], input=json.dumps(given), capture_output=True, text=True)
    got = json.loads(r.stdout) if r.returncode == 0 and r.stdout.count("\n") == 1 else (r.stderr or r.stdout)
    if got != want:
        bad = 1
        print(f"::error::{name}\n  wanted {json.dumps(want)}\n  got    {json.dumps(got)}")
    else:
        print("ok:", name)


C, N = "KubernetesCluster", "KubernetesNodePool"
private = {"type": "VRACK", "vrack": {"privateNetworkId": "n", "subnetId": "s", "defaultEgress": {"type": "MANAGED_GATEWAY"}}}
target = {"name": "a", "region": "GRA11", "plan": "FREE", "version": "1.34.1-2", "cni": {"type": "CANAL"}, "network": private}
cluster = {"id": "c1", "checksum": "x", "resourceStatus": "READY", "targetSpec": {**target, "authentication": None},
           "currentState": {"version": "1.34", "deployedVersion": "1.34.1-2",
                            "apiServer": {"access": {"publicEndpoint": {"url": "https://k"}}}}}
cd = {"autoUpgrade": {"patch": {"enabled": True}}, "apiServer": {"access": {"authorizedIps": {}}, "admissionPlugins": {}}}  # OVHcloud's defaults
flat = {**cd, **target, "version": "1.34", "id": "c1", "checksum": "x", "resourceStatus": "READY", "deployedVersion": "1.34.1-2", "url": "https://k"}
check("a full version reads as the minor one, so it isn't a change", C, "get", "responseTransform", cluster, flat)
# oasgen-provider runs findby's transform on each item of the list, not on the list (measured with 1.22.0).
check("an object from the list reads the same", C, "findby", "responseTransform", cluster, flat)
new = {"id": "c1", "checksum": "x", "resourceStatus": "CREATING", "targetSpec": {**target, "version": "1.34"}, "currentState": None}
check("a cluster that has no state yet", C, "get", "responseTransform", new,
      {**cd, **target, "version": "1.34", "id": "c1", "checksum": "x", "resourceStatus": "CREATING"})
nov = {"id": "c1", "checksum": "x", "resourceStatus": "CREATING", "targetSpec": {"name": "a"}, "currentState": None}
check("a cluster without any version", C, "get", "responseTransform", nov,
      {**cd, "name": "a", "id": "c1", "checksum": "x", "resourceStatus": "CREATING"})
up = {**cluster, "resourceStatus": "UPDATING", "targetSpec": {**target, "version": "1.35"}}
check("during an upgrade the wanted version counts", C, "get", "responseTransform", up,
      {**flat, "version": "1.35", "resourceStatus": "UPDATING"})
check("one that is being deleted doesn't match its name", C, "findby", "responseTransform", {**cluster, "resourceStatus": "DELETING"},
      {**flat, "resourceStatus": "DELETING", "name": "(being deleted)"})
check("create wraps the body", C, "create", "requestTransform", target, {"targetSpec": target})
check("an update sends only what can change", C, "update", "requestTransform",
      {"checksum": "x", "name": "a", "version": "1.34", "network": private},
      {"targetSpec": {"name": "a", "version": "1.34", "network": {"vrack": {"defaultEgress": {"type": "MANAGED_GATEWAY"}}}}})
check("a public network isn't sent in an update", C, "update", "requestTransform",
      {"checksum": "x", "name": "a", "version": "1.34", "network": {"type": "PUBLIC"}},
      {"targetSpec": {"name": "a", "version": "1.34"}})

pool = lambda **t: {"id": "p1", "checksum": "y", "resourceStatus": "READY", "targetSpec": {"name": "p", "desiredNodes": 3, **t},
                    "currentState": {"status": {"currentNodes": 3, "readyNodes": 2}}}
st = {"id": "p1", "checksum": "y", "resourceStatus": "READY", "currentNodes": 3, "readyNodes": 2}
off = {"autoscaler": {"enabled": False}}
nd = {"template": {"metadata": {"labels": {}, "annotations": {}, "finalizers": []}, "spec": {"taints": [], "unschedulable": False}}}
on = {"autoscaler": {"enabled": True, "minNodes": 1, "maxNodes": 5}}
check("a fixed pool is compared by its nodes", N, "get", "responseTransform", pool(), {**off, **nd, "name": "p", "desiredNodes": 3, **st})
check("null reads like a missing setting", N, "get", "responseTransform", pool(autoscaler=None, template={"metadata": None, "spec": {"taints": None}}),
      {**off, **nd, "name": "p", "desiredNodes": 3, **st})
check("with the autoscaler its nodes aren't compared", N, "get", "responseTransform", pool(**on), {**nd, "name": "p", **on, **st})
check("nor sent", N, "update", "requestTransform", {"checksum": "y", "desiredNodes": 1, **on}, {"targetSpec": on})
check("scaling a fixed pool", N, "update", "requestTransform", {"checksum": "y", "desiredNodes": 0},
      {"targetSpec": {"desiredNodes": 0}})
# jq on the command line can't show this one: oasgen-provider hands whole numbers over in a form its jq takes for null.
for kind, verbs in rds.items():
    for verb, v in verbs.items():
        if "null" in v.get("requestTransform", {}).get("inline", ""):
            bad = 1
            print(f"::error::{kind} {verb}: requestTransform compares with null, which drops whole numbers; use has()")
sys.exit(bad)
