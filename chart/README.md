# ovhcloud-provider-kog

Operator for OVHcloud. It turns Managed Kubernetes clusters and their node pools into Kubernetes objects: create the object and OVHcloud
creates the cluster, delete the object and OVHcloud deletes it.

**Beta.** On 1 January 2027 the published version 0.1.2, installed through Krateo, created, changed and deleted a FREE cluster with a node
pool of up to two machines on the real OVHcloud, with `oasgen-provider` 1.24.2. Earlier versions did the same on 26 December 2026 with 1.22.0 and 1.24.0.
Not tested there: a program running on the new cluster, its kubeconfig, a version upgrade, the STANDARD plan, private networks, and fetching
the login through External Secrets.

A node pool is `Ready` as soon as OVHcloud has accepted it, which can be before its machines are. `status.readyNodes` says how many are ready.

| Kind (`ovhcloud.krateo.io`) | What it is |
|---|---|
| `KubernetesCluster` | a Managed Kubernetes cluster, plan FREE or STANDARD |
| `KubernetesNodePool` | a group of equal machines in a cluster, with a fixed number or with the autoscaler |

## Before you install
- `oasgen-provider` 1.22.0 or later, but not 1.23.0; 1.24.0 is recommended. Krateo installs it.
- **Once per cluster.** A second installation of the same kinds is refused.
- Then install `ovhcloud-provider-kog-config`: it holds the project and the login.

## Use it
```yaml
apiVersion: ovhcloud.krateo.io/v1alpha1
kind: KubernetesCluster
metadata:
  name: demo
  namespace: my-team
spec:
  configurationRef: {name: ovhcloud, namespace: krateo-system}
  name: demo
  region: GRA11
  plan: FREE
  version: "1.34"
  cni: {type: CANAL}
  network: {type: PUBLIC}
```
When the object is Ready, `status.url` is the address of the cluster and `status.id` its id. **Wait for Ready before you create a node
pool.** It needs that id:
```yaml
apiVersion: ovhcloud.krateo.io/v1alpha1
kind: KubernetesNodePool
metadata:
  name: demo-workers
  namespace: my-team
spec:
  configurationRef: {name: ovhcloud, namespace: krateo-system}
  managedKubernetesId: 00000000-0000-0000-0000-000000000000
  name: workers
  desiredNodes: 1
  nodeConfig: {flavor: b3-8}
```

## Good to know
- **The machines of a node pool cost money** from their creation until they are deleted. The STANDARD plan costs money too.
- **An existing cluster with the same name and region is taken over**, and deleted with the object. OVHcloud allows several clusters with one
  name, so use names nobody else uses in the project. The same is true for a node pool with the same name in the same cluster.
- **What can change later:** for a cluster the name, the version, the address filter, automatic patches, the default egress and the load
  balancer subnet; for a node pool the number of nodes, the autoscaler and the node template. Other changes are not applied and not reported.
- **Version:** write the minor version, for example `1.34`. OVHcloud chooses the patch; `status.deployedVersion` shows it.
- **Ready means created, and later that the settings match.** It doesn't follow OVHcloud's own state afterwards: during an upgrade, or when
  OVHcloud reports an error, an object can still say Ready. `status.resourceStatus` shows OVHcloud's state
  ([issue 1407](https://github.com/krateo-platformops/oasgen-provider/issues/1407)).
- **With the autoscaler on**, OVHcloud chooses the number of nodes. `desiredNodes` then counts only at the start.
  To switch it off again, set `enabled: false`; removing the setting from the object leaves it on.
- **What the object says wins:** a change made in OVHcloud's console to a setting in the object is overwritten at the next check, within about
  3 minutes. While OVHcloud is still working on a change it can refuse the next one; the operator tries again.
- The kubeconfig is not in the status, because it is a credential. Download it in OVHcloud's console.

## Delete it
Delete every `KubernetesNodePool` and `KubernetesCluster` first, while the operator still runs. **Deleting a cluster deletes everything in it.**
Without the operator these objects can't be removed, and the clusters go on running and costing money.

These stay after you delete the operator. They do nothing and cost nothing:
- The definitions `kubernetesclusterconfigurations.ovhcloud.krateo.io` and `kubernetesnodepoolconfigurations.ovhcloud.krateo.io`, and the
  APIService `v1alpha1.ovhcloud.krateo.io`.
- The `MutatingAdmissionPolicy` and `MutatingAdmissionPolicyBinding` named `krateo-oas-version-ovhcloud-krateo-io`.
- One Secret per kind in the namespace of the installation. Its name ends in `-kubernetescluster-controller-digest-key` or
  `-kubernetesnodepool-controller-digest-key`.

A new installation works with them there. To remove them when nothing else uses `ovhcloud.krateo.io`:
```sh
kubectl delete crd kubernetesclusterconfigurations.ovhcloud.krateo.io kubernetesnodepoolconfigurations.ovhcloud.krateo.io
kubectl delete mutatingadmissionpolicybinding,mutatingadmissionpolicy krateo-oas-version-ovhcloud-krateo-io
kubectl -n krateo-system get secret -o name | grep -E 'kubernetes(cluster|nodepool)-controller-digest-key$' | xargs kubectl -n krateo-system delete
```
