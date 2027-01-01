#!/usr/bin/env bash
# Tests the one-installation check (chart/templates/once.yaml) without a cluster: the kind table against the rd-*
# templates, and the decision on fake objects, each branch with a mutated copy that must turn a case red.
set -euo pipefail
root="$(cd "$(dirname "$0")/.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

table="$(sed -n '/define "ovhcloud-provider-kog.plurals"/,/{{- end -}}/p' "$root/chart/templates/_helpers.tpl" |
  grep -E '^[A-Za-z]+: [a-z]+$' | cut -d: -f1 | sort)"
rds="$(sed -n 's/^    kind: \([A-Za-z]*\)$/\1/p' "$root"/chart/templates/rd-*.yaml | sort)"
[ "$table" = "$rds" ] || { echo "::error::the kind table differs from the rd-* templates"; diff <(echo "$table") <(echo "$rds"); exit 1; }
[ "$(echo "$table" | wc -l | tr -d ' ')" = 4 ] || { echo "::error::expected 4 kinds"; exit 1; }
echo "ok: the kind table lists the 4 kinds of the rd-* templates"

cp -R "$root/chart" "$tmp/chart"
cat > "$tmp/chart/templates/zz-test.yaml" <<'EOF'
{{- if .Values.test }}
{{- $owners := include "ovhcloud-provider-kog.foreignOwners" (dict "root" . "crds" (.Values.test.crds | default dict)) }}
{{- $refused := "" }}
{{- if $owners }}
{{- $refused = include "ovhcloud-provider-kog.ownerExists" (dict "owners" $owners "restDefinitions" (.Values.test.rds | default list)) }}
{{- end }}
apiVersion: v1
kind: ConfigMap
metadata:
  name: verdict
data:
  verdict: {{ ternary "refused" "allowed" (eq $refused "true") }}
{{- end }}
EOF
# The schema is closed; the copy used here does not need it.
rm "$tmp/chart/values.schema.json"
sed "s/CHART_VERSION/0.0.0-ci/g" "$root/chart/Chart.yaml" > "$tmp/chart/Chart.yaml"

crd() { printf '"%s":{"metadata":{"annotations":{"krateo.io/owned-by-restdefinition":"%s"}}}' "$1" "$2"; }
rd() { printf '{"metadata":{"namespace":"%s","name":"%s"}}' "${1%/*}" "${1#*/}"; }
repo=kubernetesclusters.ovhcloud.krateo.io
pg=postgresqlservices.ovhcloud.krateo.io

# name | wanted | kinds (JSON) | resourceGroup | crds | rds
cases=(
  "owner is ours|allowed|[]|ovhcloud.krateo.io|{$(crd $repo ns/me-kubernetescluster)}|[$(rd ns/me-kubernetescluster)]"
  "foreign owner, still there|refused|[]|ovhcloud.krateo.io|{$(crd $repo other/a-kubernetescluster)}|[$(rd other/a-kubernetescluster)]"
  "same release name, other namespace|refused|[]|ovhcloud.krateo.io|{$(crd $repo other/me-kubernetescluster)}|[$(rd other/me-kubernetescluster)]"
  "foreign owner, gone|allowed|[]|ovhcloud.krateo.io|{$(crd $repo other/a-kubernetescluster)}|[$(rd other/b-kubernetescluster)]"
  "no annotation|allowed|[]|ovhcloud.krateo.io|{\"$repo\":{\"metadata\":{\"name\":\"$repo\"}}}|[$(rd other/a-kubernetescluster)]"
  "no CRD|allowed|[]|ovhcloud.krateo.io|{}|[$(rd other/a-kubernetescluster)]"
  "disjoint kinds|allowed|[\"KubernetesNodePool\"]|ovhcloud.krateo.io|{$(crd $repo other/a-kubernetescluster)}|[$(rd other/a-kubernetescluster)]"
  "shared kind|refused|[\"KubernetesNodePool\",\"KubernetesCluster\"]|ovhcloud.krateo.io|{$(crd $repo other/a-kubernetescluster)}|[$(rd other/a-kubernetescluster)]"
  "an update that adds kinds|allowed|[]|ovhcloud.krateo.io|{$(crd $repo ns/me-kubernetescluster),\"$pg\":{}}|[$(rd ns/me-kubernetescluster)]"
  "a new kind that somebody else has|refused|[]|ovhcloud.krateo.io|{$(crd $repo ns/me-kubernetescluster),$(crd $pg other/a-postgresqlservice)}|[$(rd ns/me-kubernetescluster),$(rd other/a-postgresqlservice)]"
  "other resourceGroup|allowed|[]|other.example.org|{$(crd $repo other/a-kubernetescluster)}|[$(rd other/a-kubernetescluster)]"
)

run() { # prints the failed cases, one per line
  local c name want kinds group crds rds got
  for c in "${cases[@]}"; do
    IFS='|' read -r name want kinds group crds rds <<<"$c"
    printf '{"kinds":%s,"resourceGroup":"%s","test":{"crds":%s,"rds":%s}}' "$kinds" "$group" "$crds" "$rds" > "$tmp/values.json"
    got="$(helm template me "$tmp/chart" -n ns -f "$tmp/values.json" --show-only templates/zz-test.yaml |
      sed -n 's/^  verdict: //p')"
    [ "$got" = "$want" ] || echo "$name: wanted $want, got ${got:-nothing}"
  done
}

failed="$(run)"
[ -z "$failed" ] || { echo "::error::$failed"; exit 1; }
echo "ok: ${#cases[@]} cases"

helpers="$tmp/chart/templates/_helpers.tpl"
cp "$helpers" "$tmp/helpers.orig"
control() { # <branch> <sed expression>: the mutation must change the file and turn at least one case red
  sed "$2" "$tmp/helpers.orig" > "$helpers"
  if cmp -s "$helpers" "$tmp/helpers.orig"; then echo "::error::control '$1' changed nothing"; exit 1; fi
  local red
  red="$(run)"
  [ -n "$red" ] || { echo "::error::control '$1' left every case green"; exit 1; }
  echo "ok: control '$1' is red: $(echo "$red" | cut -d: -f1 | paste -sd, -)"
}
control "own owner not excluded" 's/if and $owner (ne $owner $me)/if $owner/'
control "no annotation read as an owner" 's|restdefinition" "" $crd|restdefinition" "other/a-kubernetescluster" $crd|'
control "gone owner counted" 's/{{- \$exists -}}$/true/'
control "live owner ignored" 's/{{- \$exists = "true" -}}//'
control "kinds ignored" 's/if include "ovhcloud-provider-kog.kindEnabled" (list $root $kind)/if true/'
control "resourceGroup ignored" 's/$plural $root.Values.resourceGroup/$plural "ovhcloud.krateo.io"/'

# The switch: with checkExistingInstallation false, no lookup is made. A cluster is not needed to see that: every lookup
# is replaced by a call that fails the render, so a render that succeeds made none.
cp "$tmp/helpers.orig" "$helpers"
rm "$tmp/chart/templates/zz-test.yaml"
cp "$root/chart/values.schema.json" "$tmp/chart/values.schema.json"
once="$tmp/chart/templates/once.yaml"
sed -e 's/(lookup [^)]*)/(fail "lookup-called")/' -e 's/:= lookup .* }}/:= fail "lookup-called" }}/' \
  "$root/chart/templates/once.yaml" > "$tmp/once.orig"
! grep -rE '(\(|:= )lookup "' "$tmp/once.orig" "$tmp/chart/templates" --exclude=once.yaml ||
  { echo "::error::a lookup was not replaced, or there is one outside once.yaml"; exit 1; }

switch() { # prints the failed cases, one per line
  local c name value want out got
  for c in "default||lookup" "true|true|lookup" "false|false|no-lookup" "absent, as after --reuse-values|null|lookup"; do
    IFS='|' read -r name value want <<<"$c"
    got=no-lookup
    if ! out="$(helm template me "$tmp/chart" -n ns ${value:+--set "checkExistingInstallation=$value"} 2>&1)"; then
      if grep -q lookup-called <<<"$out"; then got=lookup; else got="another error: $out"; fi
    fi
    [ "$got" = "$want" ] || echo "switch $name: wanted $want, got $got"
  done
}

cp "$tmp/once.orig" "$once"
failed="$(switch)"
[ -z "$failed" ] || { echo "::error::$failed"; exit 1; }
echo "ok: 4 switch cases, lookups only when the switch is not false"
sed 's/if ne (toString .Values.checkExistingInstallation) "false"/if true/' "$tmp/once.orig" > "$once"
if cmp -s "$once" "$tmp/once.orig"; then echo "::error::control 'switch ignored' changed nothing"; exit 1; fi
red="$(switch)"
[ -n "$red" ] || { echo "::error::control 'switch ignored' left every case green"; exit 1; }
echo "ok: control 'switch ignored' is red: $(echo "$red" | cut -d: -f1 | paste -sd, -)"
