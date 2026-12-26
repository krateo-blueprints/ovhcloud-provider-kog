#!/usr/bin/env python3
"""Builds chart/assets/*.yaml from OVHcloud's OpenAPI document.

  build-specs.py --extract FULL.json   keep the parts we use, unchanged, in hack/vendor/managed-kubernetes.json
  build-specs.py                       write chart/assets from that extract
  build-specs.py --check               fail when chart/assets differs from what would be written

FULL.json is https://eu.api.ovh.com/v2/publicCloud.json?format=openapi3. Its securitySchemes are dropped, never copied.

OVHcloud wraps every body: {"targetSpec": {...}}, plus an optional checksum on an update, which is left out. The documents written here describe the
resource without that envelope; the transforms in chart/templates/rd-*.yaml add and remove it on the wire.
"""
import json, os, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTRACT = os.path.join(ROOT, "hack/vendor/managed-kubernetes.json")
P = "publicCloud.managedKubernetes."
BASE = "/publicCloud/project/{projectId}/managedKubernetes"
CLUSTER, POOLS = BASE + "/{managedKubernetesId}", BASE + "/{managedKubernetesId}/nodepool"
POOL = POOLS + "/{nodePoolId}"
ALL = True  # keep the whole subtree

CLUSTER_FIELDS = {
    "name": ALL, "region": ALL, "plan": ALL, "version": ALL, "cni": {"type": ALL},
    "network": {"type": ALL, "vrack": ALL}, "ipAllocationPolicy": ALL, "autoUpgrade": ALL,
    "apiServer": {"access": ALL},
}
CLUSTER_UPDATE = {
    "name": ALL, "version": ALL, "autoUpgrade": ALL, "apiServer": {"access": ALL},
    "network": {"vrack": ALL},
}
# autoscaler.scaleDown is left out: its threshold is a fraction, and oasgen-provider turns every number into an integer.
AUTOSCALER = {"enabled": ALL, "minNodes": ALL, "maxNodes": ALL}
POOL_FIELDS = {**{k: ALL for k in ("name", "desiredNodes", "nodeConfig", "availabilityZone", "antiAffinity", "billingType",
                                   "template")}, "autoscaler": AUTOSCALER}
POOL_UPDATE = {"desiredNodes": ALL, "autoscaler": AUTOSCALER, "template": ALL}
# Required here although OVHcloud doesn't: an object without a name can't be found again, and an update needs the version.
# A person has to choose the number of machines they pay for.
CLUSTER_REQUIRED = ["name", "version"]
POOL_REQUIRED = ["name", "desiredNodes"]
DESCRIPTIONS = {
    "version": "Kubernetes minor version, for example 1.34. OVHcloud chooses the patch. A higher minor version upgrades the cluster.",
}


def extract(full):
    d = json.load(open(full))
    paths = {p: d["paths"][p] for p in (BASE, CLUSTER, POOLS, POOL)}
    schemas, todo = {}, [paths]
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            ref = x.get("$ref", "")
            if ref.startswith("#/components/schemas/") and ref.rsplit("/", 1)[1] not in schemas:
                name = ref.rsplit("/", 1)[1]
                schemas[name] = d["components"]["schemas"][name]
                todo.append(schemas[name])
            todo += list(x.values())
        elif isinstance(x, list):
            todo += x
    for item in paths.values():
        for op in item.values():
            if isinstance(op, dict):
                op.pop("security", None)
    json.dump({"source": "https://eu.api.ovh.com/v2/publicCloud.json?format=openapi3", "paths": paths,
               "schemas": schemas}, open(EXTRACT, "w"), indent=1, sort_keys=True)


class Vendor:
    def __init__(self):
        self.d = json.load(open(EXTRACT))

    def node(self, s, keep=ALL):
        """The schema with references resolved, reduced to the fields in keep."""
        s = dict(s)
        for part in s.pop("allOf", []) + ([{"$ref": s.pop("$ref")}] if "$ref" in s else []):
            target = self.d["schemas"][part["$ref"].rsplit("/", 1)[1]] if "$ref" in part else part
            s = {**self.node(target, keep), **s}
        out = {k: s[k] for k in ("type", "description", "format", "enum") if k in s}
        if "properties" in s:
            unknown = set() if keep is ALL else set(keep) - set(s["properties"])
            if unknown:
                sys.exit(f"OVHcloud's document has no field {sorted(unknown)}")
            fields = {k: v for k, v in s["properties"].items() if keep is ALL or k in keep}
            out["properties"] = {k: self.node(v, ALL if keep is ALL else keep[k]) for k, v in fields.items()}
            req = [r for r in s.get("required", []) if r in fields]
            if req:
                out["required"] = req
        if "items" in s:
            out["items"] = self.node(s["items"])
        if isinstance(s.get("additionalProperties"), dict):
            out["additionalProperties"] = self.node(s["additionalProperties"])
        return out

    def schema(self, name, keep):
        return self.node({"$ref": "#/" + P + name}, keep)


def ok(schema=None):
    r = {"description": "OK"}
    if schema:
        r["content"] = {"application/json": {"schema": schema}}
    return {"200": r}


def build(kind):
    v = Vendor()
    string = lambda t: {"type": "string", "description": t}
    if kind == "kubernetescluster":
        coll, item, ids = BASE, CLUSTER, []
        idp = "managedKubernetesId"
        spec, upd = v.schema("ClusterTargetSpec", CLUSTER_FIELDS), v.schema("ClusterUpdateTargetSpec", CLUSTER_UPDATE)
        spec["required"] = sorted(set(spec.get("required", [])) | set(CLUSTER_REQUIRED))
        for s in (spec, upd):
            s["properties"]["version"]["description"] = DESCRIPTIONS["version"]
        extra = {"deployedVersion": string("Full Kubernetes version that runs now, for example 1.34.1-2"),
                 "url": string("Address of the cluster's API server, available once it is ready")}
    else:
        coll, item, ids = POOLS, POOL, ["managedKubernetesId"]
        idp = "nodePoolId"
        spec, upd = v.schema("NodepoolTargetSpec", POOL_FIELDS), v.schema("NodepoolUpdateTargetSpec", POOL_UPDATE)
        spec["required"] = sorted(set(spec.get("required", [])) | set(POOL_REQUIRED))
        count = lambda t: {"type": "integer", "description": t}
        extra = {"currentNodes": count("Nodes that exist now"), "readyNodes": count("Nodes that are ready")}
    # The answer carries every field of the spec, but promises none of them: OVHcloud omits what it hasn't got.
    answer = {"type": "object", "properties": {**spec["properties"], "id": string("OVHcloud's id"),
              "checksum": string("Checksum of the current settings"), # Without OVHcloud's list of values: a new one would make the whole status unwritable.
              "resourceStatus": string("State at OVHcloud, for example CREATING, READY, UPDATING or ERROR"), **extra}}
    text = {"projectId": "Id of the Public Cloud project", "managedKubernetesId": "Id of the cluster (status.id of a KubernetesCluster)",
            "nodePoolId": "Id of the node pool"}
    params = lambda *n: [{"name": x, "in": "path", "required": True, "description": text[x], "schema": {"type": "string"}} for x in n]
    body = lambda s: {"required": True, "content": {"application/json": {"schema": s}}}
    return {
        "openapi": "3.0.0",
        # oasgen-provider makes this the version of the Kubernetes kind. It isn't OVHcloud's: that is v2, in the address below.
        "info": {"title": f"OVHcloud {kind}, trimmed and without its envelope", "version": "v1alpha1"},
        "servers": [{"url": "https://eu.api.ovh.com/v2"}],
        "security": [{"bearer": []}],
        "paths": {
            coll: {"get": {"operationId": "list", "parameters": params("projectId", *ids),
                           "responses": ok({"type": "array", "items": answer})},
                   "post": {"operationId": "create", "parameters": params("projectId", *ids), "requestBody": body(spec),
                            "responses": ok(answer)}},
            item: {"get": {"operationId": "get", "parameters": params("projectId", *ids, idp), "responses": ok(answer)},
                   "put": {"operationId": "update", "parameters": params("projectId", *ids, idp), "requestBody": body(upd),
                           "responses": ok(answer)},
                   "delete": {"operationId": "delete", "parameters": params("projectId", *ids, idp), "responses": ok()}},
        },
        "components": {"securitySchemes": {"bearer": {"type": "http", "scheme": "bearer"}}},
    }


def main(a):
    if a[:1] == ["--extract"]:
        extract(a[1]); a = []
    bad = 0
    for kind in ("kubernetescluster", "kubernetesnodepool"):
        f = os.path.join(ROOT, "chart/assets", kind + ".yaml")
        # JSON is YAML, needs no library, and can't be mistyped.
        new = "# Generated by hack/build-specs.py. Don't edit.\n" + json.dumps(build(kind), indent=2) + "\n"
        if a == ["--check"]:
            if not os.path.exists(f) or open(f).read() != new:
                print(f"::error::{f} is not what hack/build-specs.py writes"); bad = 1
        else:
            open(f, "w").write(new)
    sys.exit(bad)


main(sys.argv[1:])
