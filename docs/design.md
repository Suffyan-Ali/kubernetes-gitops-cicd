# Architecture and engineering decisions

[Overview](../README.md) · [Setup](start.md) · [Release guide](release.md) · [Diagnostics](testing.md)

![CI and GitOps lifecycle](pipeline.svg)

## One source revision, two identities

The service embeds the Git commit in its executable. This makes `/version` a useful diagnostic. The immutable object used for deployment is the registry manifest digest. The Docker image ID identifies the local image configuration and can differ from a pushed manifest digest. The pipeline uses each identifier for a specific job.

| Evidence | Source | Use |
| --- | --- | --- |
| Source revision | `git rev-parse HEAD` | Identify the code that served a request |
| Local image ID | `reports/image.id` | Run and test this build on one Docker daemon |
| Tested local ID | `reports/verified.id` | Ensure the publisher receives the same candidate after the cluster test |
| Registry manifest | `reports/release.ref` or publication summary | Pin the registry path and SHA-256 digest in Git |
| Desired state revision | Git commit changing the environment JSON | Establish who moved traffic and when |

A release run builds its candidate once. It also builds a separate baseline fixture from the same source with a different revision string. The fixture makes a switch and rollback observable without publishing a second persistent package. A later independent run can rebuild the same commit. Promote the digest from the successful publishing run.

## Separation of responsibilities

1. GitHub Actions or Jenkins checks the application and renders Kubernetes objects. The automated workflow has read-only repository permission. Pull requests do not install Argo CD or access package credentials.
2. Docker compiles a static binary and places it in a scratch image, running as UID 65532. Readiness and identity checks run against that container. Trivy blocks high and critical findings and fails if the Go binary was not detected.
3. On main, kind runs a disposable control plane. Its container runtime pulls images from a local registry. The script does not modify the operator's regular kubeconfig.
4. The optional publisher pushes the tested image ID to GitHub Container Registry (GHCR) using the commit as a lookup tag. The release operator records the digest returned by the push. Do not deploy the lookup tag.
5. A pull request changes one environment file. Argo CD observes the merged chart and values. Helm renders manifests. Argo CD owns reconciliation, pruning and health reporting. There is no competing Helm release controller.
6. The Kubernetes Deployment controller converges the two slots. A readiness probe decides whether a Pod can serve. The EndpointSlice controller publishes the selected ready addresses. The Service routes new connections to available endpoints.

## Why three Applications

The [AppProject](../gitops/project.yaml) limits source repositories and destination namespaces. It allows only Services and Deployments as directly managed namespaced objects. Pre-create the namespaces. The chart does not create cluster-wide resources. Argo CD's installation itself needs administrative access on the disposable cluster.

| Application | Namespace | Values file |
| --- | --- | --- |
| [probe-dev](../gitops/dev.yaml) | probe-dev | [dev.json](../chart/dev.json) |
| [probe-staging](../gitops/staging.yaml) | probe-staging | [staging.json](../chart/staging.json) |
| [probe-production](../gitops/production.yaml) | probe-production | [production.json](../chart/production.json) |

All three watch main. JSON is valid Helm values input and allows deterministic updates with Python's standard library. The same chart is shared, so a chart edit can affect every initialized environment. Review those changes across environments and version the chart independently if staged chart upgrades are required. Namespaces in this project are logical divisions in one lab cluster. For production, consider independent clusters, protected repositories and separately scoped controller credentials.

## Routing model

![Release states and ready endpoint counts](routing.svg)

Each Deployment owns a distinct `slot` label. Both carry `app=probe`. The primary Service matches the active slot except during a canary, when it selects both slots. The preview Service always matches the inactive slot. Keep the namespace dedicated so unrelated Pods cannot accidentally satisfy the selector.

| Step | Primary selector | Ready primary endpoints at convergence | Preview |
| --- | --- | --- | --- |
| Initial | app=probe, slot=blue | 3 blue | 1 green, same image |
| Prepare B | app=probe, slot=blue | 3 blue | 1 green running B |
| Canary B | app=probe | 3 blue and 1 green | 1 green |
| Switch to B | app=probe, slot=green | 3 green | 1 blue |
| Roll back | app=probe, slot=blue | 3 blue | 1 green |

A switch changes selectors and replica counts in the same sync. They converge asynchronously. During the change the new active slot may have only one ready Pod. Test capacity and pre-scale the candidate before using this pattern with demanding traffic. Existing connections may continue to the old slot. Use a weighted layer-seven routing controller for a measured traffic split and a metrics-aware rollout controller for automated analysis.

## Security and operational limits

- The Pod has a read-only filesystem, no added Linux capabilities, no mounted Kubernetes API token, no privilege escalation and a runtime-default seccomp profile.
- The runtime contains only a Go executable. This reduces the installed package surface. Continue scanning Go dependencies and the build environment.
- The public manifest contains no registry credentials. A private package needs an existing read-only pull secret in each relevant namespace.
- The temporary registry uses HTTP inside the disposable test network. Use authenticated TLS for a shared registry. The lab exposes no public application listener.
- The release helper checks the order of transitions locally. A person with direct Git write access could bypass it. Require reviews and protect the deployment branch before trusting it for sensitive workloads.
- Application-level auto-sync includes pruning and self-healing. Changes made directly with kubectl can be reversed. The rollback procedure changes desired state in Git.

## References

[Argo CD automated sync](https://argo-cd.readthedocs.io/en/stable/user-guide/auto_sync/) · [Helm in Argo CD](https://argo-cd.readthedocs.io/en/stable/user-guide/helm/) · [kind local registry](https://kind.sigs.k8s.io/docs/user/local-registry/) · [Kubernetes Services](https://kubernetes.io/docs/concepts/services-networking/service/) · [EndpointSlices](https://kubernetes.io/docs/concepts/services-networking/endpoint-slices/) · [Jenkins Pipeline](https://www.jenkins.io/doc/book/pipeline/syntax/) · [GitHub container publishing](https://docs.github.com/en/actions/tutorials/publish-packages/publish-docker-images)
