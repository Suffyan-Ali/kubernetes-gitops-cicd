#!/usr/bin/env bash
# An operator explicitly runs this after authenticating to GHCR.
set -euo pipefail
cd "$(dirname "$0")/.."
id=$(cat reports/verified.id)
cmp reports/image.id reports/verified.id
revision=$(git rev-parse HEAD)
[[ "$(docker inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$id")" == "$revision" ]]
[[ -z "$(git status --porcelain --untracked-files=no)" ]] || { echo 'Use a clean checkout'; exit 1; }
target=ghcr.io/suffyan-ali/kubernetes-gitops-cicd
docker tag "$id" "$target:$revision"
docker push "$target:$revision" | tee reports/push.log
digest=$(grep -oE 'digest: sha256:[a-f0-9]{64}' reports/push.log | tail -1 | cut -d' ' -f2)
echo "$target@$digest" | tee reports/release.ref
