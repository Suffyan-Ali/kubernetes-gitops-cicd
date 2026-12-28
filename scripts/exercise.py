"""Exercise Argo CD on an isolated kind cluster using temporary image overrides."""
import json
import os
import subprocess
import sys
import time

import yaml
from release import ROOT, transition

def ready_names(slices):
    # While a selector matches no Pods, an EndpointSlice can carry endpoints: null.
    return [ep["targetRef"]["name"] for obj in slices["items"]
            for ep in (obj.get("endpoints") or []) if ep.get("conditions", {}).get("ready")]


def k(*args, body=None):
    return subprocess.run(["kubectl", "--context", context, "--request-timeout=12s", *args],
                          input=body, check=True, capture_output=True, text=True).stdout


def until(label, predicate, seconds=210):
    timeout = time.monotonic() + seconds
    detail = "waiting for controller"
    while time.monotonic() < timeout:
        try:
            ok, detail = predicate()
            if ok:
                print("PASS:", label, detail, flush=True)
                return
        except subprocess.CalledProcessError as err:
            detail = err.stderr
        except (KeyError, json.JSONDecodeError) as err:
            detail = str(err)
        time.sleep(3)
    raise RuntimeError(f"{label} timed out: {detail}")


def get(ns, resource):
    return json.loads(k("-n", ns, "get", resource, "-o", "json"))


def settled(v):
    status = get("argocd", "application/probe-dev").get("status", {})
    sync = status.get("sync", {})
    if sync.get("status") != "Synced" or sync.get("revision") != revision or status.get("health", {}).get("status") != "Healthy":
        return False, str(status.get("conditions", sync))
    for slot in ["blue", "green"]:
        d = get("probe-dev", "deployment/probe-" + slot)
        spec, live = d["spec"], d.get("status", {})
        count = 3 if v["active"] == slot else 1
        if (spec["template"]["spec"]["containers"][0]["image"] != v[slot]
                or spec["replicas"] != count or live.get("observedGeneration") != d["metadata"]["generation"]
                or any(live.get(f) != count for f in ["availableReplicas", "updatedReplicas", "replicas"])):
            return False, f"waiting for {slot} image and replicas"
    other = "green" if v["active"] == "blue" else "blue"
    evidence = {}
    for svc in ("probe", "probe-preview"):
        slot = other if svc == "probe-preview" else v["active"]
        want = {slot: 1 if svc == "probe-preview" else 3}
        if v["mode"] == "canary" and svc == "probe":
            want[other] = 1
        expected_selector = {"app": "probe"}
        if len(want) == 1:
            expected_selector["slot"] = slot
        selector = get("probe-dev", "service/" + svc)["spec"]["selector"]
        if selector != expected_selector:
            return False, f"{svc} selector {selector} has not converged"
        slices = json.loads(k("-n", "probe-dev", "get", "endpointslices", "-l",
                              "kubernetes.io/service-name=" + svc, "-o", "json"))
        names = ready_names(slices)
        counts = {s: sum(name.startswith("probe-" + s + "-") for name in names) for s in want}
        if counts != want or len(names) != sum(want.values()):
            return False, f"{svc} endpoint names: {names}"
        path = f"/api/v1/namespaces/probe-dev/services/http:{svc}:http/proxy/version"
        response = json.loads(k("get", "--raw", path))
        if response["slot"] not in want or response["environment"] != "dev" or response["pod"] not in names:
            return False, str(response)
        expected = revision if v[response["slot"]] == candidate else "baseline"
        if response["revision"] != expected:
            return False, str(response)
        evidence[svc] = counts
    return True, str(evidence)


if __name__ == "__main__":
    context, revision, baseline, candidate = sys.argv[1:]
    if not context.startswith("kind-delivery-ci-") or not os.environ.get("KUBECONFIG"):
        sys.exit("This exercise requires the disposable context created by e2e.sh")

    app = yaml.safe_load((ROOT / "gitops/dev.yaml").read_text())
    source = app["spec"]["source"]
    source["targetRevision"] = revision
    # The public chart comes from Git. Ephemeral registry URLs only exist inside this test.
    v = dict(environment="dev", active="blue", mode="stable", blue="", green="", previous=False, pullSecret="")
    for action, image in [("init", baseline), ("prepare", candidate), ("canary", None),
                          ("switch", None), ("rollback", None)]:
        v = transition(v, action, image)
        source["helm"]["values"] = json.dumps(v)
        k("apply", "-f", "-", body=json.dumps(app))
        until(action, lambda: settled(v))

    patched = json.loads(k("-n", "probe-dev", "patch", "service", "probe", "--type=merge",
                           "-p", '{"spec":{"selector":{"slot":"broken"}}}', "-o", "json"))
    if patched["spec"]["selector"].get("slot") != "broken":
        raise RuntimeError("selector fault injection did not take effect")
    until("Argo CD repaired selector drift", lambda: settled(v))
