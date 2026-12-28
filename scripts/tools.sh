#!/usr/bin/env bash
# Install CI tools in a project-local directory on Linux x86_64.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(uname -sm) == 'Linux x86_64' ]] || { echo 'Use upstream packages for your architecture'; exit 1; }
mkdir -p .tools
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
get() {
  curl -fsSL --retry 3 --max-time 180 "$1" -o "$tmp/artifact"
  echo "$2  $tmp/artifact" | sha256sum -c -
  if [[ "$3" == kind ]]; then
    install -m 0755 "$tmp/artifact" .tools/kind
  else
    tar -xzf "$tmp/artifact" -C .tools "$3"
  fi
}
get https://github.com/kubernetes-sigs/kind/releases/download/v0.33.0/kind-linux-amd64 \
  aee6151561422756b764a4ae28e7f44cda5af5a9eead3cc9985112b1de8d8e0d kind
get https://github.com/yannh/kubeconform/releases/download/v0.8.0/kubeconform-linux-amd64.tar.gz \
  9bc2bffbf71f261128533edaf912153948b7ff238f9a531ae6d34466ec287883 kubeconform
get https://github.com/aquasecurity/trivy/releases/download/v0.77.0/trivy_0.77.0_Linux-64bit.tar.gz \
  c9504e6ff8184b91e8e7266c84ad8538f76347f1e5488e07cb083855883cd9a6 trivy
echo 'Add the repository .tools directory to PATH for this session.'
