#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for f in scripts/*.sh; do bash -n "$f"; done
test -z "$(gofmt -l app)" || { gofmt -l app; exit 1; }
go vet ./...
go test -count=1 -v ./...
python3 scripts/test_release.py
# Synthetic digests are used for rendering only.
a="example.invalid/probe@sha256:$(printf 'a%.0s' {1..64})"
b="example.invalid/probe@sha256:$(printf 'b%.0s' {1..64})"
for env in dev staging production; do
  helm lint chart --strict -f "chart/$env.json" --set-string "blue=$a,green=$b"
  for mode in preview canary stable; do
    helm template probe chart -f "chart/$env.json" --set-string "blue=$a,green=$b,mode=$mode" |
      kubeconform -strict -summary -kubernetes-version 1.37.0
  done
done
