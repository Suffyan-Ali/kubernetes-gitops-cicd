#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
candidate=$(cat reports/image.id)
revision=$(git rev-parse HEAD)
[[ "$(docker inspect -f '{{index .Config.Labels "org.opencontainers.image.revision"}}' "$candidate")" == "$revision" ]]
scratch=$(mktemp -d)
export KUBECONFIG="$scratch/kubeconfig"
name="delivery-ci-$(basename "$scratch" | tr -cd '[:alnum:]' | tr '[:upper:]' '[:lower:]')"
context="kind-$name"
registry="$name-registry"
reg_id=""
cleanup() {
  status=$?
  set +e
  if ((status != 0)); then
    kubectl --context "$context" get pods -A
    kubectl --context "$context" -n argocd get events --sort-by=.lastTimestamp | tail -30
    kubectl --context "$context" -n argocd get application probe-dev -o yaml
    kubectl --context "$context" -n probe-dev get events --sort-by=.lastTimestamp | tail -25
  fi
  kind delete cluster --name "$name"
  if [[ -n "$reg_id" ]]; then docker rm -fv "$reg_id" >/dev/null; fi
  rm -rf "$scratch"
}
trap cleanup EXIT
kind create cluster --name "$name" --wait 120s \
  --image kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5
reg_id=$(docker run -d --name "$registry" --network kind -p 127.0.0.1::5000 \
  registry:3@sha256:b16f50434f3fc0f545c4b340b166b0d80f229c027859729bff1407396d006586)
port=$(docker port "$reg_id" 5000/tcp | head -1 | cut -d: -f2)
registry_path="/etc/containerd/certs.d/localhost:$port"
for node in $(kind get nodes --name "$name"); do
  docker exec "$node" mkdir -p "$registry_path"
  printf '[host."http://%s:5000"]\n' "$registry" |
    docker exec -i "$node" tee "$registry_path/hosts.toml" >/dev/null
done
image="localhost:$port/team/probe"
# The baseline is a test fixture from the same source with a distinct revision label.
docker build --build-arg REVISION=baseline -t "$image:baseline" .
docker tag "$candidate" "$image:candidate"
for tag in baseline candidate; do
  docker push "$image:$tag" | tee "$scratch/$tag.log"
  digest=$(grep -oE 'digest: sha256:[a-f0-9]{64}' "$scratch/$tag.log" | tail -1 | cut -d' ' -f2)
  echo "$image@$digest" > "$scratch/$tag.ref"
done
bash scripts/argo.sh "$context"
python3 scripts/exercise.py "$context" "$revision" "$(cat "$scratch/baseline.ref")" "$(cat "$scratch/candidate.ref")"
echo "$candidate" > reports/verified.id
