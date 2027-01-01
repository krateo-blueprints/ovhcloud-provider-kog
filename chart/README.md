# ovhcloud-provider-kog

Operator for OVHcloud. It turns Managed Kubernetes clusters, their node pools, and PostgreSQL services with their databases into Kubernetes
objects: create the object and OVHcloud creates the cluster or the service, delete the object and OVHcloud deletes it.

**Beta for the two Kubernetes kinds.** On 1 January 2027 the published version 0.1.2, installed through Krateo, created, changed and deleted a FREE cluster with a node
pool of up to two machines on the real OVHcloud, with `oasgen-provider` 1.24.2. Earlier versions did the same on 26 December 2026 with 1.22.0 and 1.24.0.
Not tested there: a program running on the new cluster, its kubeconfig, a version upgrade, the STANDARD plan, private networks, and fetching
the login through External Secrets.

A node pool is `Ready` as soon as OVHcloud has accepted it, which can be before its machines are. `status.readyNodes` says how many are ready.

**Beta for PostgreSQL.** On 1 January 2027 the published version 0.2.0, installed through Krateo, was used on the real OVHcloud, with `oasgen-provider` 1.24.2: a service with one
node (plan essential, PostgreSQL 16) and a database in it were created, used, changed and deleted. 40 checks, none failed:
- The service was Ready after about 6 minutes and could be reached at once. It was ordered once, although the operator was restarted in the middle.
- A row was written and read back over TLS. Nothing was changed at OVHcloud in the 6 minutes when nothing changed here.
- An address range that was taken away could no longer connect; added again, it could.
- A service protected against deleting stayed, and was deleted once the protection was off.

Not tested there: several nodes, other plans and versions, a bigger disk or flavor, private networks, restoring a backup, two services with one name, and
an error from OVHcloud while it creates a service.

| Kind (`ovhcloud.krateo.io`) | What it is |
|---|---|
| `KubernetesCluster` | a Managed Kubernetes cluster, plan FREE or STANDARD |
| `KubernetesNodePool` | a group of equal machines in a cluster, with a fixed number or with the autoscaler |
| `PostgreSQLService` | a Managed Database service with PostgreSQL |
| `PostgreSQLDatabase` | a database in such a service |

## Before you install
- `oasgen-provider` 1.22.0 or later, but not 1.23.0, 1.24.1 or 1.25.0; 1.24.2 is recommended. Krateo installs it.
- **Once per cluster.** A second installation of the same kinds is refused.
- Then install `ovhcloud-provider-kog-config`: it holds the project and the login.
- **Updating from 0.1:** update this chart first, then the settings, and give the service account the permissions for PostgreSQL that the
  settings list. Existing clusters and node pools stay as they are. If you don't want the new kinds, name the ones you want in `kinds`.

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

## PostgreSQL
```yaml
apiVersion: ovhcloud.krateo.io/v1alpha1
kind: PostgreSQLService
metadata:
  name: shop
  namespace: my-team
spec:
  configurationRef: {name: ovhcloud, namespace: krateo-system}
  description: shop            # its name in OVHcloud
  region: eu-west-gra
  version: "16"
  plan: essential              # these four decide what you pay
  flavor: db1-7
  nodesCount: 1
  storage: {size: {value: 80, unit: GB}}
  network:
    authorizedIps:
      rules:                   # who may connect
        - {cidr: 203.0.113.0/24, description: office}
```
Ready takes several minutes. Then `status.host` and `status.port` are the address. **Wait for Ready before you create a database.** It needs `status.id` of the service:
```yaml
apiVersion: ovhcloud.krateo.io/v1alpha1
kind: PostgreSQLDatabase
metadata:
  name: orders
  namespace: my-team
spec:
  configurationRef: {name: ovhcloud, namespace: krateo-system}
  serviceId: 00000000-0000-0000-0000-000000000000
  name: orders
```
- **What costs money:** each node, by plan and flavor, and the disk, from the creation until the service is deleted. After that OVHcloud still
  charges for the backups it keeps. A `PostgreSQLDatabase` costs nothing extra. Nothing that decides the price has a default here.
- **Who may connect has no default either.** An empty list is refused, because at OVHcloud it means everybody. To let everybody in on purpose,
  write `0.0.0.0/0`. Write each range with its first address, for example `203.0.113.0/24` and not `203.0.113.7/24`.
- **Users and passwords are not part of it.** OVHcloud shows a password only once, in its answer to creating a user or resetting the password,
  and `oasgen-provider` can't put it into a Secret yet. Every service has an administrator that OVHcloud creates: set its password, or create
  more users, in OVHcloud's console, and keep the password in a Secret yourself.
- **What can change later:** the name, plan, flavor, version, number of nodes, disk size, address ranges, backup and
  maintenance times, and the protection against deleting. OVHcloud decides which steps it allows. Region and private network can't change, nor
  can the name of a database. A setting that you remove from the object stays as it was in OVHcloud.
- **To delete the object and keep the service or the database,** first set the annotation `krateo.io/deletion-policy: orphan`:
  ```sh
  kubectl -n my-team annotate postgresqlservices.ovhcloud.krateo.io shop krateo.io/deletion-policy=orphan
  ```
  OVHcloud then keeps it, and it goes on costing money. This works for the two Kubernetes kinds as well.
- **Deleting a `PostgreSQLService` deletes the service with all its databases and users.** OVHcloud takes a last backup and keeps the backups
  until they expire; how long depends on the plan. Until then you can create a new service from them in OVHcloud's console, or delete them there.
- **Deleting a `PostgreSQLDatabase` deletes its data for good.** Only the backups of the whole service still have it.
- With `deletionProtected: true` OVHcloud refuses to delete the service. Set it to `false` first, wait for Ready, then delete the object.
  Deleted it too early? Switch the protection off in OVHcloud's console. The operator tries again about every 3 minutes.
- **Don't rename a database with SQL before its object is Ready.** The operator wouldn't find it any more: it creates a new, empty database, or
  the object can be deleted and the renamed database stays. It never deletes the renamed one. Once the object has its `status.id`, a new name
  does no harm.
- **An existing service with the same name and region is taken over**, and deleted with the object. The same is true for a database with the same
  name in the same service, but not for the default one that OVHcloud creates (`defaultdb`): that name is refused.
- **The names `template0`, `template1` and `postgres` belong to PostgreSQL.** For `template1` the object says that the API refused the login
  (`AuthorizationDenied`). The login is fine, the name isn't: delete the object and choose another one.
- If OVHcloud answers the order with an error but creates the service anyway, the operator finds it and doesn't order a second one. The object
  can then say Ready too early: look at `status.resourceStatus`.
- **A service object that says `CreateOutcomeUnknown` and doesn't go away:** OVHcloud answered the order with an error, and the operator can't find
  the service. It waits, because a second order could cost twice. Look in OVHcloud's console. If the service is there, give the operator a few
  minutes. If it isn't, set the annotation above, delete the object and create it again. Don't remove
  `krateo.io/external-create-pending` instead: that orders at once.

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
Delete every `KubernetesNodePool`, `KubernetesCluster`, `PostgreSQLDatabase` and `PostgreSQLService` first, while the operator still runs.
**Deleting a cluster or a service deletes everything in it.** Without the operator these objects can't be removed, and the clusters and services
go on running and costing money.

These stay after you delete the operator. They do nothing and cost nothing:
- The definitions `kubernetesclusterconfigurations`, `kubernetesnodepoolconfigurations`, `postgresqlserviceconfigurations` and
  `postgresqldatabaseconfigurations`, each with `.ovhcloud.krateo.io` behind it, and the APIService `v1alpha1.ovhcloud.krateo.io`.
- The `MutatingAdmissionPolicy` and `MutatingAdmissionPolicyBinding` named `krateo-oas-version-ovhcloud-krateo-io`.
- One Secret per kind in the namespace of the installation. Its name ends in `-controller-digest-key`, with the kind in small letters
  before it.

A new installation works with them there. To remove them when nothing else uses `ovhcloud.krateo.io`:
```sh
kubectl delete crd kubernetesclusterconfigurations.ovhcloud.krateo.io kubernetesnodepoolconfigurations.ovhcloud.krateo.io \
  postgresqlserviceconfigurations.ovhcloud.krateo.io postgresqldatabaseconfigurations.ovhcloud.krateo.io
kubectl delete mutatingadmissionpolicybinding,mutatingadmissionpolicy krateo-oas-version-ovhcloud-krateo-io
kubectl -n krateo-system get secret -o name | grep -E '(kubernetes(cluster|nodepool)|postgresql(service|database))-controller-digest-key$' | xargs kubectl -n krateo-system delete
```
