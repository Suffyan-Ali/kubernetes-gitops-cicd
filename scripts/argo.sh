#!/usr/bin/env bash
# Install on a new lab cluster only. Explicit context required.
set -euo pipefail
cd "$(dirname "$0")/.."
context=${1:?Usage: bash scripts/argo.sh kind-delivery}
[[ "$context" == kind-delivery* ]] || { echo "Expected a dedicated kind-delivery context"; exit 1; }
k() { kubectl --context "$context" "$@"; }
manifest=$(mktemp)
trap 'rm -f "$manifest"' EXIT
curl -fsSL --retry 3 --max-time 120 \
  https://raw.githubusercontent.com/argoproj/argo-cd/v3.6.7/manifests/core-install.yaml -o "$manifest"
echo "4ef58c3726ada9932de025ac6891cf473e2aefacfbf4d70b63a44f287947094f  $manifest" | sha256sum -c -
for ns in argocd probe-dev probe-staging probe-production; do
  k create namespace "$ns" --dry-run=client -o yaml | k apply -f -
done
k -n argocd apply --server-side -f "$manifest"
k wait --for=condition=Established crd/applications.argoproj.io crd/appprojects.argoproj.io --timeout=90s
for service in deploy/argocd-redis deploy/argocd-repo-server statefulset/argocd-application-controller; do
  k -n argocd rollout status "$service" --timeout=300s
done
k apply -f gitops/project.yaml
