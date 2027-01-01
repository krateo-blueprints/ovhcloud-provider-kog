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


def run(kind, verb, way, given):
    return subprocess.run(["jq", "-c", rds[kind][verb][way]["inline"]], input=json.dumps(given), capture_output=True, text=True)


def refused(name, kind, verb, given, text):
    """The program must stop with an error that says why: then nothing is sent."""
    global bad
    r = run(kind, verb, "requestTransform", given)
    if r.returncode and text in r.stderr and not r.stdout:
        print("ok:", name)
    else:
        bad = 1
        print(f"::error::{name}\n  wanted an error with {text!r}\n  got    {r.stdout or r.stderr}")


def check(name, kind, verb, way, given, want):
    global bad
    r = run(kind, verb, way, given)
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

S, D = "PostgreSQLService", "PostgreSQLDatabase"
rule = {"cidr": "203.0.113.0/24", "description": "office"}
want = {"description": "shop", "plan": "business", "flavor": "db1-7", "version": "16", "nodesCount": 2, "deletionProtected": False,
        "storage": {"size": {"unit": "GB", "value": 160}}, "backup": {"regions": ["eu-west-gra"], "time": "03:00"},
        "maintenanceWindow": {"startTimeUtc": "02:00"}, "network": {"authorizedIps": {"rules": [rule]}}}
door = lambda host, public: {"component": "POSTGRESQL", "domain": host, "port": 5432, "scheme": "postgresql", "public": public, "uri": "postgresql://" + host}
service = {"id": "s1", "checksum": "z", "resourceStatus": "READY", "currentTasks": [],
           "targetSpec": {**want, "prometheusEnabled": None, "advancedConfiguration": {},
                          "network": {"authorizedIps": {"rules": [{**rule, "createdAt": "2025-01-15T10:00:00Z"}]}}},
           "currentState": {**want, "region": "eu-west-gra", "status": "READY", "nodes": [], "storage": {**want["storage"], "type": "HIGH_SPEED"},
                            "network": {"authorizedIps": {"rules": [rule]}, "networkId": None, "subnetId": None},
                            "endpoints": [{**door("read.h", None), "component": "POSTGRESQL_READ"}, door("h", None)]}}
read = {**want, "region": "eu-west-gra", "id": "s1", "checksum": "z", "resourceStatus": "READY", "host": "h", "port": 5432}
check("a service reads like the object that asked for it", S, "get", "responseTransform", service, read)
check("a service from the list reads the same", S, "findby", "responseTransform", service, read)
now = service["currentState"]
check("without a region in the answer, the one of the first node counts", S, "findby", "responseTransform",
      {**service, "currentState": {**{k: v for k, v in now.items() if k != "region"}, "nodes": [{"location": {"region": "eu-west-gra"}}]}}, read)
check("a service that has no state yet", S, "get", "responseTransform", {**service, "resourceStatus": "CREATING", "currentState": None},
      {**{k: v for k, v in read.items() if k not in ("region", "host", "port")}, "resourceStatus": "CREATING"})
check("what OVHcloud leaves out of targetSpec is taken from what runs now", S, "get", "responseTransform", {**service, "targetSpec": {"nodesCount": None}}, read)
check("a refused change stays visible: what was asked for counts", S, "get", "responseTransform",
      {**service, "targetSpec": {**service["targetSpec"], "nodesCount": 3}}, {**read, "nodesCount": 3})
check("full versions and seconds read as the short ones", S, "get", "responseTransform",
      {**service, "targetSpec": {**service["targetSpec"], "version": "16.4", "backup": {"regions": ["eu-west-gra"], "time": "03:00:00"},
                                 "maintenanceWindow": {"startTimeUtc": "02:00:00"}}}, read)
check("a public address that OVHcloud reports isn't a difference, and the other address is shown", S, "get", "responseTransform",
      {**service, "targetSpec": {**want, "network": {**want["network"], "public": True}},
       "currentState": {**now, "endpoints": [door("pub", True), door("priv", False)]}}, {**read, "host": "priv"})
check("with only one address, that one is shown", S, "get", "responseTransform",
      {**service, "currentState": {**now, "endpoints": [door("pub", True)]}}, {**read, "host": "pub"})
check("a service that is being deleted doesn't match its name", S, "findby", "responseTransform", {**service, "resourceStatus": "DELETING"},
      {**read, "resourceStatus": "DELETING", "description": "(being deleted)"})
order = {**want, "region": "eu-west-gra"}
check("create wraps the body of a service", S, "create", "requestTransform", order, {"targetSpec": order})
check("a change of a service sends only what can change", S, "update", "requestTransform",
      {**order, "network": {**want["network"], "networkId": "n", "subnetId": "s"}}, {"targetSpec": want})
check("a setting that isn't in the object isn't sent", S, "update", "requestTransform",
      {"description": "shop", "nodesCount": 0, "network": {"authorizedIps": {"rules": [rule]}}},
      {"targetSpec": {"description": "shop", "nodesCount": 0, "network": {"authorizedIps": {"rules": [rule]}}}})
for verb in ("create", "update"):
    for name, network in (("an empty list", {"authorizedIps": {"rules": []}}), ("no list", {}), ("a null list", {"authorizedIps": {"rules": None}})):
        refused(f"{verb}: {name} of address ranges would let everybody in", S, verb, {**order, "network": network}, "rules is empty")
    refused(f"{verb}: a service without a name couldn't be found again", S, verb, {**order, "description": ""}, "description is empty")
check("a database", D, "get", "responseTransform", {"id": "d1", "name": "app", "default": False, "checksum": "c"}, {"id": "d1", "name": "app"})
check("the default database isn't taken over", D, "findby", "responseTransform", {"id": "d0", "name": "defaultdb", "default": True},
      {"id": "d0", "name": "(default database)"})
check("a database is ordered by its name", D, "create", "requestTransform", {"name": "app"}, {"name": "app"})
refused("the default database can't be ordered", D, "create", {"name": "defaultdb"}, "defaultdb is the default database")
# jq on the command line can't show this one: oasgen-provider hands whole numbers over in a form its jq takes for null.
for kind, verbs in rds.items():
    for verb, v in verbs.items():
        if "null" in v.get("requestTransform", {}).get("inline", ""):
            bad = 1
            print(f"::error::{kind} {verb}: requestTransform compares with null, which drops whole numbers; use has()")
sys.exit(bad)
