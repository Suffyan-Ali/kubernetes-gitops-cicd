# Kubernetes CI/CD and GitOps

[![Delivery checks](https://github.com/Suffyan-Ali/kubernetes-gitops-cicd/actions/workflows/verify.yml/badge.svg)](https://github.com/Suffyan-Ali/kubernetes-gitops-cicd/actions/workflows/verify.yml)

**Can you prove which build served a request and bring the previous release back without rebuilding it?**

This project follows one Go service from a Git commit to a running Kubernetes Pod. The service returns its source revision, environment, deployment slot and Pod name. You can compare that response with the exact image selected in Git, then watch Argo CD repair a deliberately broken Service selector.

[Ubuntu walkthrough](docs/start.md) · [Architecture](docs/design.md) · [Release guide](docs/release.md) · [Testing and recovery](docs/testing.md) · [Workflow runs](https://github.com/Suffyan-Ali/kubernetes-gitops-cicd/actions/workflows/verify.yml)

![A tested Docker image moves from CI to a registry. Git review selects its digest and Argo CD reconciles three namespaces.](docs/pipeline.svg)

## Try it on a disposable cluster

Use an Ubuntu x86-64 machine with Docker Engine, Go, kubectl, Helm, Python, jq and Make. Follow the [installation steps](docs/start.md) first. The cluster test needs a public commit that Argo CD can fetch.

```bash
git clone https://github.com/Suffyan-Ali/kubernetes-gitops-cicd.git
cd kubernetes-gitops-cicd
python3 -m venv .venv
source .venv/bin/activate
pip install PyYAML==6.0.3
bash scripts/tools.sh
make e2e
```

The test uses kind, a temporary loopback registry and an isolated kubeconfig. It creates a Kubernetes cluster, installs Argo CD Core, verifies five release states, introduces selector drift and checks recovery. Cleanup removes the test cluster and registry on exit. No AWS account or persistent registry login is needed.

| Command | What it verifies |
| --- | --- |
| `make check` | Go tests and vet, release rules, Helm routing and strict Kubernetes schemas |
| `make image` | All checks plus a Docker build, HTTP smoke test and a Trivy gate for high and critical vulnerabilities |
| `make e2e` | The full path through the registry and Argo CD to EndpointSlices and HTTP responses |
| `make publish` | Explicit operator action that pushes the verified local image ID to GHCR after login |

## Blue-green and canary releases

![Preview, canary and switched Service selectors with the ready Pod counts for each slot](docs/routing.svg)

In preview, the primary Service keeps serving blue while the preview Service reaches green. A canary temporarily selects both slots. Three blue endpoints and one green endpoint describe **capacity**, not a guaranteed request percentage. A switch moves the primary selector to green. A rollback reselects the previous digest.

The [release tool](scripts/release.py) edits just one environment file. Staging requires the same stable digest in development, and production requires it in staging. Each step is reviewed in Git. The [operator guide](docs/release.md) explains how to publish, initialize a namespace, preview, promote, abort and roll back.

## What runs automatically

- [GitHub Actions](.github/workflows/verify.yml) runs the checks and image scan for pull requests. A push to main also exercises Kubernetes and Argo CD on an isolated runner.
- [Jenkins](Jenkinsfile) offers a multibranch pipeline using the same scripts on an isolated Linux agent. Choose one publisher per revision.
- [Publishing to GHCR](.github/workflows/publish.yml) is an explicit, owner-only workflow on main. Its release run tests the candidate before uploading that exact local image ID.
- [Argo CD](gitops/project.yaml) watches the Helm chart and environment file after you bootstrap the corresponding Application. Repository defaults contain no fictional deployed images. A blank environment fails rendering until initialized.

## Explore the implementation

| Area | Entry points |
| --- | --- |
| Application | [Go HTTP service](app/main.go) · [Tests](app/main_test.go) · [Dockerfile](Dockerfile) |
| Release logic | [Transitions](scripts/release.py) · [Routing tests](scripts/test_release.py) · [Helm resources](chart/templates/release.yaml) |
| Desired state | [Development](chart/dev.json) · [Staging](chart/staging.json) · [Production](chart/production.json) |
| Controllers | [Dev](gitops/dev.yaml) · [Staging](gitops/staging.yaml) · [Production](gitops/production.yaml) |
| Live test | [Cluster harness](scripts/e2e.sh) · [Endpoint and drift assertions](scripts/exercise.py) |

**Scope** — This is a single-cluster lab with three logical environments. The automated cluster exercise uses the dev namespace and temporary image overrides. It does not require publishing a package, running Jenkins or changing an existing cluster. See the [test boundaries](docs/testing.md) before adapting it to a production system.

**Suffyan Ali** · [GitHub](https://github.com/Suffyan-Ali) · [LinkedIn](https://www.linkedin.com/in/suffyanali/) · [Project 01 — AWS EKS with Terraform](https://github.com/Suffyan-Ali/aws-eks-terraform-platform)
