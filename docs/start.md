# Ubuntu walkthrough

[Overview](../README.md) · [Design](design.md) · [Release guide](release.md) · [Troubleshooting](testing.md)

Start with a disposable local cluster. This exercise does not need an AWS account, EKS credentials, a persistent registry, Jenkins or an existing Argo CD installation. It requires internet access to download dependencies and fetch the public Git revision.

## 1. Prepare the machine

Use Ubuntu on x86-64. Allow a practical starting budget of four CPU cores, 8 GiB of available memory and 15 GiB of disk. The embedded container registry listens on a random loopback port. Run these commands from an ordinary account on a machine where you are authorized to use Docker.

Install the base packages.

```bash
sudo apt-get update
sudo apt-get install -y git make curl jq ca-certificates python3 python3-venv
```

Use the upstream instructions for the four runtime tools. Verify checksums before installation.

| Tool | Reference version | What it does here |
| --- | --- | --- |
| [Go](https://go.dev/doc/install) | 1.27.5 | Runs application tests and vet. The module specifies the minimum language version. |
| [Docker Engine](https://docs.docker.com/engine/install/ubuntu/) | Supported Linux Engine with BuildKit | Builds two local images and runs the kind node and temporary registry. |
| [kubectl](https://kubernetes.io/docs/tasks/tools/install-kubectl-linux/) | 1.37.x | Inspects the disposable Kubernetes 1.37 cluster. |
| [Helm](https://helm.sh/docs/intro/install/) | 3.19.2 | Lints and renders the two-slot chart. |

```bash
go version
docker version
kubectl version --client
helm version --short
```

Both the Docker client and server must respond. Docker daemon access is powerful. Use an isolated development host and never expose the socket to application containers.

## 2. Create your workspace

```bash
mkdir -p "$HOME/projects"
cd "$HOME/projects"
git clone https://github.com/Suffyan-Ali/kubernetes-gitops-cicd.git
cd kubernetes-gitops-cicd
python3 -m venv .venv
source .venv/bin/activate
python -m pip install PyYAML==6.0.3
bash scripts/tools.sh
export PATH="$PWD/.tools:$PATH"
kind version
kubeconform -v
trivy --version
```

[tools.sh](../scripts/tools.sh) downloads kind 0.33.0, Kubeconform 0.8.0 and Trivy 0.77.0 and compares each SHA-256 checksum with its pinned value. A mismatch stops installation. It writes only to `.tools` and temporary storage. The Makefile already adds this directory to PATH. Activate the Python environment again in a new terminal.

## 3. Understand the service

```bash
ENVIRONMENT=dev SLOT=blue go run ./app
```

In another terminal run the following.

```bash
curl -i http://127.0.0.1:8080/healthz
curl -i http://127.0.0.1:8080/readyz
curl -fsS http://127.0.0.1:8080/version | jq .
```

The first two endpoints return HTTP 200 while the server is ready. The JSON response shows `revision`, `environment`, `slot` and `pod`. A local run uses the placeholder revision `local` and the host name. A Docker build embeds the Git commit. Stop the process with Ctrl+C before continuing. The server marks itself unready and allows outstanding requests to drain.

## 4. Choose the level of verification

Use the highest level your machine supports. Each higher level includes the preceding steps.

```bash
make check
```

Go formatting, static analysis, HTTP handler tests, release transitions and Helm contracts run first. Kubeconform validates nine rendered bundles against versioned Kubernetes schemas. It fetches schemas over the network. The example registry in this step is intentionally unreachable because no Pod is created.

```bash
make image
```

The [image script](../scripts/image.sh) builds a static Go executable into a scratch image, starts it on an ephemeral local port, checks its identity and scans the image. Inspect `reports/trivy.json`. The script records the local image ID only after the scanner recognizes the Go binary and the severity gate succeeds.

```bash
make e2e
```

The [cluster script](../scripts/e2e.sh) creates a uniquely named kind cluster with a temporary kubeconfig. It starts a local registry, registers the endpoint with the node's container runtime, and pushes two test references. Argo CD Core reads the Helm chart from the public commit under test. CI overrides only the test release values on the temporary Application.

Run this step from a clean public commit on the repository's main branch. A local unpushed commit is unavailable to Argo CD. If using a fork, update the source URL in all Applications, the project allowlist and publishing configuration before running a fork-specific pipeline.

## 5. Read the evidence

Look for successful checks named `init`, `prepare`, `canary`, `switch`, `rollback` and `Argo CD repaired selector drift`. They verify controller state, the requested image and observed replicas, ready EndpointSlice membership and the identity returned over the Kubernetes Service proxy. The [testing guide](testing.md) explains how to investigate failures.

## 6. Cleanup

The test removes its temporary registry, kubeconfig and kind cluster on normal exit and most errors. The local Docker cache and reports can remain. After a host interruption, list resources first.

```bash
kind get clusters
docker ps -a --filter name=delivery-ci-
docker image ls delivery-probe
```

Remove only the failed run's identified cluster and container. Replace the example names with the exact matches. Avoid global prune commands.

```bash
kind delete cluster --name delivery-ci-EXACT_ID
docker rm -fv delivery-ci-EXACT_ID-registry
```

Continue to the [persistent lab guide](release.md) if you want to observe changes after merging real Git commits.
