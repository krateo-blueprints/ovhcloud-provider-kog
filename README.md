# ovhcloud-provider-kog

OVHcloud resources as Kubernetes objects, made with Krateo's [oasgen-provider](https://github.com/krateo-platformops/oasgen-provider).

**Alpha.** Kubernetes was tested on the real OVHcloud on 26 December 2026. PostgreSQL was tested only against a stand-in for it.

Machines, networks and volumes are not part of it: OVHcloud offers those through OpenStack, which has its own operators.

Both charts are in the index `https://krateo-blueprints.github.io/charts/operators`.

| Folder | What it is |
|---|---|
| [`chart`](chart/README.md) | the operator: `KubernetesCluster`, `KubernetesNodePool`, `PostgreSQLService` and `PostgreSQLDatabase` |
| [`config-chart`](config-chart/README.md) | its settings: project and login |
| `hack` | builds the interface descriptions from OVHcloud's own document, and the checks |

To refresh OVHcloud's document:
```sh
curl -o /tmp/ovh.json 'https://eu.api.ovh.com/v2/publicCloud.json?format=openapi3'
python3 hack/build-specs.py --extract /tmp/ovh.json
```
