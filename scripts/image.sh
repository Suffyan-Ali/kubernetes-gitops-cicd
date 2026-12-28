#!/usr/bin/env bash
# Build the candidate once. Reuse its local content ID through release.
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p reports
rm -f reports/image.id reports/verified.id
revision=$(git rev-parse HEAD)
docker build --build-arg REVISION="$revision" -t "delivery-probe:$revision" .
id=$(docker image inspect "delivery-probe:$revision" --format '{{.Id}}')
cid=$(docker run -d --read-only --cap-drop ALL --security-opt no-new-privileges \
  -e ENVIRONMENT=smoke -e SLOT=blue -p 127.0.0.1::8080 "$id")
trap 'docker rm -f "$cid" >/dev/null' EXIT
base="http://$(docker port "$cid" 8080/tcp | head -1)"
curl --retry 8 --retry-connrefused --max-time 8 -fsS "$base/readyz"
curl -fsS "$base/version" | jq -e --arg rev "$revision" \
  '.revision==$rev and .slot=="blue" and .environment=="smoke"'
trivy image --image-src docker --scanners vuln --severity HIGH,CRITICAL --exit-code 1 \
  --no-progress --format json --output reports/trivy.json "delivery-probe:$revision"
jq -e 'any(.Results[]; .Type=="gobinary")' reports/trivy.json >/dev/null
echo "PASS: smoke response and Trivy HIGH/CRITICAL gate for $id"
echo "$id" > reports/image.id
