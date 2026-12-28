# Verification and incident runbook

[Overview](../README.md) · [Ubuntu setup](start.md) · [Design](design.md) · [Release guide](release.md)

## How to read the evidence

Open [Delivery checks](https://github.com/Suffyan-Ali/kubernetes-gitops-cicd/actions/workflows/verify.yml). Select a main-branch push, open the verify job and expand the Argo CD step. A green pull request run alone does not include the live cluster exercise.

| Test | Evidence | Boundary |
| --- | --- | --- |
| Go service | Version JSON, cache policy, readiness during drain, liveness and invalid methods | Handler tests run in memory. Docker adds a real HTTP request. |
| Release rules | Nine Python tests, including rejected tags, out-of-order changes and abort behavior | The CLI is a guard for operators. Git permissions and review rules must also protect main. |
| Helm behavior | Selector checks across three environments, both active slots and three modes | The test uses synthetic digests for offline rendering. |
| Kubernetes schemas | 3 environments × 3 modes × 4 objects = 36 strict checks | Schema checks cannot establish runtime access or cluster capacity. |
| Container | Source revision from a running container, then a Trivy scan of that same image | A passing high/critical gate reflects the database at scan time. |
| Temporary environment | Argo CD Application state, observed Deployment generations, image references, ready EndpointSlices and HTTP responses | The cluster exercise runs in dev on a single kind node, with temporary registry overrides. |
| Manual release | Publisher summary and digest, reviewed environment commit and post-sync evidence | GHCR permissions, real staging or production, and Jenkins require independent operator setup. |

The server, chart, routing assertions and GitOps resources are all in this repository. CI never opens an external application endpoint. The HTTP test uses the Kubernetes API Service proxy. It exercises endpoint selection and the backend response. It does not benchmark kube-proxy, ingress, external DNS or an internet load balancer.

## Expected lifecycle

| Assertion in the live job | Required observation |
| --- | --- |
| init | Primary has three blue endpoints. Preview has one green endpoint. Both serve the baseline. |
| prepare | Main traffic remains blue. Preview returns the tested source revision from green. |
| canary | Primary sees exactly three ready blue endpoints and one ready green endpoint. Preview remains green. |
| switch | Green serves the primary. Blue remains reachable on preview. |
| rollback | Blue serves the primary again. The candidate remains in the green slot. |
| Argo CD repaired selector drift | After patching the Service to select an absent slot, the expected selector, endpoint membership and response return. |

The test waits for the intended source revision, `Synced` and `Healthy`, desired replica counts, ready addresses and a response from a named ready Pod. Each transition has a timeout. A failed run prints Pod states, the Application and recent namespace events before teardown.

## Diagnostic sequence

Use these commands against your own persistent kind lab from the [release guide](release.md). GitHub-hosted test clusters are removed after each job.

```bash
CTX=kind-delivery-lab
NS=probe-dev
k() { kubectl --context "$CTX" -n "$NS" "$@"; }
kubectl --context "$CTX" -n argocd get application "$NS" -o yaml
k get deployment,pods,svc -o wide
k get pods -L slot -o wide
k get endpointslices -l kubernetes.io/service-name=probe -o yaml
k get events --sort-by=.metadata.creationTimestamp | tail -25
```

Start with the source revision. A healthy Pod can still run the wrong build.

| Symptom | Inspect | Corrective action |
| --- | --- | --- |
| Helm rejects an empty slot | Environment JSON and last successful publish summary | Initialize the environment with a real digest first. |
| Application shows ComparisonError | Status conditions and repo-server logs | Check the allowlist, Git URL, revision, values file and registry reference format. |
| Application stays OutOfSync | Sync result and controller events | Resolve the rejected object, missing namespace or RBAC rule. Confirm the exact Git revision. |
| ImagePullBackOff | `k describe pod POD_NAME` | Verify digest existence, package visibility, node architecture and namespace pull credentials. |
| Deployment stuck at zero ready | `k logs deploy/probe-green`, probe port and request path | Fix the candidate or abort before switching. Do not disable readiness just to complete a rollout. |
| Ready Pods, zero Service endpoints | `k get svc probe -o yaml` and actual Pod labels | Match app and slot labels. Inspect live drift before editing Git. |
| Unexpected canary share | Ready endpoint counts, client connection reuse and session affinity | Measure fresh connections separately. Use a weighted router for exact shares. |
| Trivy database download fails | Network access, registry rate limits and scanner output | Restore database access and rerun. Keep the release blocked. |
| No healthy target after rollback | Deployment image, retained registry digest, dependencies and any schema migration | Restore a compatible known-good release or use the application-specific recovery procedure. |

## Reproduce drift on a disposable lab

This temporarily interrupts new requests through the development Service. Use only a lab with no other users. Start from a healthy stable state. Capture the desired slot first.

```bash
k get svc probe -o jsonpath='{.spec.selector.slot}{"\n"}'
k patch svc probe --type=merge -p '{"spec":{"selector":{"slot":"broken"}}}'
k get svc probe -w
```

After the original selector returns, press Ctrl+C. Confirm EndpointSlices are populated and test the response. If reconciliation stops, inspect Application conditions and restore the last reviewed state through Argo CD.

```bash
k get endpointslices -l kubernetes.io/service-name=probe -o wide
k get --raw "/api/v1/namespaces/$NS/services/http:probe:http/proxy/version" | jq .
```

## Capture an incident report

Record the UTC start time, Git commit, digest, active slot and symptom. Include the first failed check, the evidence that separated a routing error from an application error, the corrective change and the first confirmed healthy response. Measure recovery from observed timestamps. Redact credentials, internal hostnames and sensitive logs before sharing. Keep measured results separate from expectations.
