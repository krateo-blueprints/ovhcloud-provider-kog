# ovhcloud-provider-kog-config

Settings for `ovhcloud-provider-kog`: in which Public Cloud project it works, and with which login. Install it after that chart, in the same
namespace, once its kinds exist.

**Alpha.** Fetching and renewing the token is tested against a stand-in for OVHcloud, not yet against OVHcloud itself.

## Before you install
1. The `external-secrets` operator. It fetches a new access token before the old one ends (OVHcloud's tokens last an hour).
2. A service account in OVHcloud with a policy for **this one project** and only for its Managed Kubernetes clusters.
3. A Secret in this namespace with that service account:
   ```sh
   kubectl -n krateo-system create secret generic ovhcloud-service-account --from-file=client-id --from-file=client-secret
   kubectl -n krateo-system label secret ovhcloud-service-account external-secrets.io/type=webhook
   ```
   The first command reads two files, so the values don't end up in your shell's history. External Secrets only reads this Secret with
   that label: without it no token arrives.

## Settings
| Setting | Default | What it does |
|---|---|---|
| `projectId` | none, required | the project in which everything is created. A person who creates a cluster can't choose another one |
| `configurationName` | `ovhcloud` | the name objects use in `spec.configurationRef` |
| `renewToken` | `true` | fetch tokens with External Secrets. Off: you keep a valid token in the Secret `ovhcloud-token`, key `token` |
| `serviceAccountSecretName` | `ovhcloud-service-account` | the Secret from step 3 |
| `tokenSecretName` | `ovhcloud-token` | the Secret with the current token |
| `refreshInterval` | `30m` | how often a new token is fetched |

## Is it working?
- **With `renewToken: true`** the installation is Ready once the first token has arrived. If it stays at "not ready", look at the ExternalSecret
  `ovhcloud-token`: usually the Secret from step 3 is missing or has no label.
- **With `renewToken: false`** Krateo shows the installation as "unknown", not as Ready, because the settings have no state of their own. That is
  not an error.

## Delete it
Delete every cluster and node pool first. Without these settings the operator can't reach OVHcloud, and they go on running and costing money.
The Secret with the service account stays: you created it.
