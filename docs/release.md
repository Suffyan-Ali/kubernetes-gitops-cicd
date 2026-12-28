# Publish, promote and roll back

[Overview](../README.md) · [Ubuntu setup](start.md) · [Architecture](design.md) · [Diagnostics](testing.md)

Use this path for a lasting lab after completing the disposable test. It publishes a package and changes the Git repository you choose. The default automated checks only push to a short-lived registry inside the test. The shell examples assume ownership of the configured repository. For a fork, change the owner, registry target, source URLs, workflow owner guard and AppProject allowlist together.

## 1. Choose one CI publisher

### GitHub Actions

1. Check that [Delivery checks](https://github.com/Suffyan-Ali/kubernetes-gitops-cicd/actions/workflows/verify.yml) is green for your intended source revision.
2. From the owner account, open [Publish verified image](https://github.com/Suffyan-Ali/kubernetes-gitops-cicd/actions/workflows/publish.yml), choose main and explicitly confirm publication. This workflow uses a separate runner and tests its own candidate before publication.
3. The workflow checks the verified image ID against the candidate ID, logs in with the job's short-lived package token and pushes to GHCR. No repository-write token or cluster kubeconfig is required.
4. Copy the full registry reference from the job summary. It must contain `@sha256:` followed by 64 lowercase hexadecimal digits. Save the run URL with the release notes.

### Jenkins multibranch pipeline

The [Jenkinsfile](../Jenkinsfile) provides an alternative runner for the same scripts. Configure a multibranch job so the main-branch condition works.

1. On an isolated Linux x86-64 agent, install Docker, Go, Helm, kubectl, jq, Python with PyYAML and the tools from [the setup guide](start.md). Make executables available on the agent PATH. Use a fresh workspace and a disposable Docker daemon. Never send untrusted pull requests to a privileged agent with credentials.
2. Install Pipeline, Git, GitHub Branch Source, Credentials Binding and Timestamper support. Label the agent `linux-docker`. Create a Multibranch Pipeline pointing at the repository, using `Jenkinsfile` at its root. Limit discovery to trusted branches for this job.
3. Scan the repository and run main with `PUBLISH=false`. Check the test, scan and cluster stages. The post step archives the Trivy report and any release reference before clearing the workspace.
4. For approved publishing only, configure a scoped Jenkins username/password credential named `ghcr-publisher`. Use a GHCR identity with package-write access and restrict the credential to the trusted job. Configure the `release-managers` group for the manual input step. A trusted main build with `PUBLISH=true` must pass the checks and receive that approval.
5. Read `reports/release.ref` from the build artifacts. The credential is bound only in the publication step. Do not store tokens in the repository or console output.

Do not let two publishers compete over the same tag. If you use a trusted local machine, `make e2e` followed by an approved registry login and `make publish` uses the same local image ID. These commands must run in the same clean checkout on the same Docker daemon. Local report files are convenience checks, not signed attestations.

## 2. Create an isolated long-lived lab

Do this only on a fresh, dedicated kind cluster. The installation includes cluster-wide RBAC and CRDs. The helper requires a context beginning with `kind-delivery`. Do not target a shared cluster.

```bash
export PATH="$PWD/.tools:$PATH"
kind create cluster --name delivery-lab --wait 120s
export CTX=kind-delivery-lab
kubectl --context "$CTX" get nodes
bash scripts/argo.sh "$CTX"
kubectl --context "$CTX" -n argocd get pods
kubectl --context "$CTX" -n argocd get appproject delivery
```

The script verifies the upstream Argo CD Core manifest checksum, creates three destination namespaces, installs the controllers and applies the [restricted project](../gitops/project.yaml). Argo CD Core uses kubectl for this exercise. No dashboard or public port is required.

Check registry access before you continue. Public repositories can have private container packages. For private images, arrange a read-only pull credential through your approved secret system in each destination namespace. Set `pullSecret` to its Kubernetes Secret name in that environment's JSON. Never put the token or Docker configuration in Git. The empty default is appropriate only when nodes can pull without that Secret.

## 3. Initialize the environments

Start from a clean and up-to-date main branch. The blank image fields prevent an accidental deploy of an unrelated image. Save the first **real** verified digest as `IMAGE_A`.

```bash
read -rp "First verified registry reference: " IMAGE_A
git switch main
git pull --ff-only
git switch -c release/dev-initial
python3 scripts/release.py dev init "$IMAGE_A"
helm template probe chart -f chart/dev.json | kubeconform -strict -summary -kubernetes-version 1.37.0
git diff -- chart/dev.json
git add chart/dev.json
git commit -m "Initialize development with the verified digest"
git push -u origin HEAD
```

Open a pull request. Compare the digest with the publisher summary, check the rendered Service selectors and wait for the checks. Merge after review. Then activate the Application for this environment once.

```bash
git switch main
git pull --ff-only
kubectl --context "$CTX" apply -f gitops/dev.yaml
kubectl --context "$CTX" -n argocd get application probe-dev -w
```

Wait for `Synced` and `Healthy`, then press Ctrl+C. Verify the HTTP response as described in step 4. Repeat the same branch, review, merge and Application bootstrap for each next row, in order.

| Destination | Command on its own branch | File to commit | Apply once after merge |
| --- | --- | --- | --- |
| Staging | `python3 scripts/release.py staging init "$IMAGE_A"` | `chart/staging.json` | `kubectl --context "$CTX" apply -f gitops/staging.yaml` |
| Production lab | `python3 scripts/release.py production init "$IMAGE_A"` | `chart/production.json` | `kubectl --context "$CTX" apply -f gitops/production.yaml` |

Each environment starts with the same digest in both slots. There is no previous distinct release to roll back to yet. After bootstrap, each Application follows the main branch automatically.

## 4. Verify a release

```bash
ENV=dev
NS="probe-$ENV"
kubectl --context "$CTX" -n argocd get application "probe-$ENV" \
  -o json | jq '{sync:.status.sync,health:.status.health,conditions:.status.conditions}'
kubectl --context "$CTX" -n "$NS" get deployments,pods -L slot
kubectl --context "$CTX" -n "$NS" get endpointslices -l kubernetes.io/service-name=probe -o wide
for svc in probe probe-preview; do
  kubectl --context "$CTX" get --raw "/api/v1/namespaces/$NS/services/http:$svc:http/proxy/version" | jq .
done
```

Compare the active image reference in Git with the Deployment container image. Verify that the returned Pod exists in the intended slot. The source revision in the application can differ from the later Git commit that approved promotion. Allow reconciliation time and inspect the exact revision in the Application status.

## 5. Release a second digest

Publish a second service revision and save its full reference as `IMAGE_B`. Follow the same pull request process as in step 3 **for each transition**. Start each new change from updated main. Wait for the preceding change to sync and pass verification.

```bash
read -rp "Second verified registry reference: " IMAGE_B
python3 scripts/release.py dev prepare "$IMAGE_B"
```

After merge, the primary service must still return A. The preview service should return B. The operator can then choose an immediate blue-green switch or a canary first.

| Decision | Command | Expected effect after merge |
| --- | --- | --- |
| Try the candidate alongside the active release | `python3 scripts/release.py dev canary` | Primary selects three active endpoints and one candidate when ready |
| Switch directly from preview or finish a canary | `python3 scripts/release.py dev switch` | Primary selects B and preserves A for rollback |
| Reject a candidate before switch | `python3 scripts/release.py dev abort` | Both slots use A and the primary selects only the active slot |
| Recover after a switch | `python3 scripts/release.py dev rollback` | The previous stable slot becomes active again |

After B is stable in dev, run `python3 scripts/release.py staging prepare "$IMAGE_B"` and repeat preview, verification and switch for staging. Do the same for production only after B is stable in staging. Keep each environment change separate. The helper checks the immediate upstream environment at preparation time. Recheck upstream state during review. Protect main with required reviews and CI checks to keep direct edits from bypassing your process.

## 6. Recovery and cleanup

A rollback is available once after a switch until a new preparation overwrites the inactive slot. If the previous slot has been replaced, retrieve the last known-good file from the appropriate Git commit on a recovery branch.

```bash
git log --oneline -- chart/production.json
read -rp "Known-good promotion commit: " GOOD
git restore --source="$GOOD" -- chart/production.json
git diff -- chart/production.json
```

Confirm that the image still exists and is compatible with any data changes. Open a recovery PR and verify reconciliation. A direct `kubectl rollout undo` can be overwritten by self-healing.

For a dedicated lab, confirm the cluster name with `kind get clusters`, then remove only that lab with `kind delete cluster --name delivery-lab`. This removes its workloads and controllers. GHCR packages and Git history remain. Review package retention separately and keep any digests needed for rollback.
