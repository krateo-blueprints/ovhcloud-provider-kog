{{/*
  ovhcloud-provider-kog.kindEnabled: whether this release renders a kind.

  Called as (list . "<Kind>") at the top of every rd-* and configmap-* template. The result is
  "true" or empty, so it can be used directly in an `if`.

  EMPTY MEANS ALL, deliberately. The CDC stores defaults on the composition, so a default list of
  names would freeze forever and never render a kind added by a later chart version.
*/}}
{{- define "ovhcloud-provider-kog.kindEnabled" -}}
{{- $root := index . 0 -}}
{{- $kind := index . 1 -}}
{{- if or (not $root.Values.kinds) (has $kind $root.Values.kinds) -}}true{{- end -}}
{{- end -}}

{{/*
The plural of each kind's CRD, as oasgen-provider names it. A table, not a rule. hack/test-once.sh checks that it lists
exactly the kinds of the rd-* templates; a new kind needs a line here.
*/}}
{{- define "ovhcloud-provider-kog.plurals" -}}
KubernetesCluster: kubernetesclusters
KubernetesNodePool: kubernetesnodepools
PostgreSQLService: postgresqlservices
PostgreSQLDatabase: postgresqldatabases
{{- end -}}

{{/*
ovhcloud-provider-kog.foreignOwners: the owners, other than this release, of the CRDs of the enabled kinds.

Called as (dict "root" . "crds" <CRD name -> the object found, or empty>). oasgen-provider writes the owner of a CRD
as <namespace>/<RestDefinition name> in an annotation. Returns the foreign ones separated by spaces, or empty.
*/}}
{{- define "ovhcloud-provider-kog.foreignOwners" -}}
{{- $root := .root -}}
{{- $crds := .crds -}}
{{- $owners := list -}}
{{- range $kind, $plural := include "ovhcloud-provider-kog.plurals" $root | fromYaml -}}
{{- if include "ovhcloud-provider-kog.kindEnabled" (list $root $kind) -}}
{{- $crd := index $crds (printf "%s.%s" $plural $root.Values.resourceGroup) | default dict -}}
{{- $owner := dig "metadata" "annotations" "krateo.io/owned-by-restdefinition" "" $crd -}}
{{- $me := printf "%s/%s-%s" $root.Release.Namespace $root.Release.Name (lower $kind) -}}
{{- if and $owner (ne $owner $me) -}}{{- $owners = append $owners $owner -}}{{- end -}}
{{- end -}}
{{- end -}}
{{- join " " $owners -}}
{{- end -}}

{{/*
ovhcloud-provider-kog.ownerExists: "true" when one of the owners is still there.

Called as (dict "owners" <result of foreignOwners> "restDefinitions" <the RestDefinitions found>).
*/}}
{{- define "ovhcloud-provider-kog.ownerExists" -}}
{{- $owners := splitList " " .owners -}}
{{- $exists := "" -}}
{{- range .restDefinitions -}}
{{- if has (printf "%s/%s" .metadata.namespace .metadata.name) $owners -}}{{- $exists = "true" -}}{{- end -}}
{{- end -}}
{{- $exists -}}
{{- end -}}
