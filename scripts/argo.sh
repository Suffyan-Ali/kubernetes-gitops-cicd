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
# Keep the upstream Redis release, but pin the multi-platform Docker Official
# Image directly. Verify the upstream installer before changing this one line.
upstream='public.ecr.aws/docker/library/redis:8.10.1-alpine'
redis='docker.io/library/redis:8.10.1-alpine@sha256:ef216d85ec44f4fdf7c0e6df2d1757a4734ed32fbb278cabd3181b5a27353b79'
[[ $(grep -Fc "image: $upstream" "$manifest") == 1 ]] || { echo "Check upstream Redis image"; exit 1; }
sed -i "s|image: $upstream$|image: $redis|" "$manifest"
grep -Fq "image: $redis" "$manifest"
for ns in argocd probe-dev probe-staging probe-production; do
  k create namespace "$ns" --dry-run=client -o yaml | k apply -f -
done
k -n argocd apply --server-side -f "$manifest"
# A new CRD can report conditions: null. Wait for an explicit Established
# condition on both definitions, even when those first reads are incomplete.
wait_for_crds() {
  local deadline=$((SECONDS + 90))
  while (( SECONDS < deadline )); do
    if k get crd applications.argoproj.io appprojects.argoproj.io --request-timeout=8s -o json |
      jq -e '(.items | length) == 2 and all(.items[];
        any((.status.conditions // [])[]; .type == "Established" and .status == "True"))' >/dev/null; then
      echo "Both Argo CD resource definitions are established"
      return 0
    fi
    sleep 2
  done
  echo "Timed out waiting for the Argo CD resource definitions" >&2
  k get crd applications.argoproj.io appprojects.argoproj.io -o wide >&2
  return 1
}
wait_for_crds
for service in deploy/argocd-redis deploy/argocd-repo-server statefulset/argocd-application-controller; do
  k -n argocd rollout status "$service" --timeout=300s
done
k apply -f gitops/project.yaml
