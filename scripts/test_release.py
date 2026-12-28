import json
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml
from exercise import ready_names
from release import ROOT, ENVS, validate, transition, change

A, B = ["registry.local:5001/team/probe@sha256:" + x * 64 for x in "ab"]


def empty(env="dev"):
    return dict(environment=env, active="blue", mode="stable", blue="", green="",
                previous=False, pullSecret="")


def render(v, expect_success=True):
    result = subprocess.run(["helm", "template", "probe", str(ROOT / "chart"), "-f", "-"],
                            input=json.dumps(v), text=True, capture_output=True)
    if expect_success and result.returncode:
        raise AssertionError(result.stderr)
    if not expect_success:
        if result.returncode == 0:
            raise AssertionError("invalid values accepted")
        return
    return list(yaml.safe_load_all(result.stdout))


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.start = transition(empty(), "init", A)
        self.preview = transition(self.start, "prepare", B)

    def test_canary_and_rollback(self):
        canary = transition(self.preview, "canary")
        self.assertEqual(canary["active"], "blue")
        active = transition(canary, "switch")
        self.assertEqual(active[active["active"]], B)
        prior = transition(active, "rollback")
        self.assertEqual(prior[prior["active"]], A)
        with self.assertRaises(ValueError):
            transition(prior, "rollback")

    def test_abort_removes_bad_image(self):
        for v in [self.preview, transition(self.preview, "canary")]:
            self.assertEqual(transition(v, "abort"), self.start)

    def test_alternate_slots(self):
        v = transition(self.preview, "switch")
        next_v = transition(v, "prepare", A)
        self.assertEqual(next_v["active"], "green")
        self.assertEqual(transition(next_v, "switch")["active"], "blue")

    def test_invalid_order(self):
        for action in ["switch", "canary", "abort", "rollback"]:
            with self.assertRaises(ValueError):
                transition(self.start, action)
        with self.assertRaises(ValueError):
            transition(self.preview, "prepare", B)

    def test_immutable_images(self):
        for bad in ["nginx:latest", "ghcr.io/team/app:tag", A[:-1], ""]:
            with self.assertRaises(ValueError):
                transition(empty(), "init", bad)
            render({**self.start, "blue": bad}, False)

    def test_promotion_checks(self):
        stage = transition(empty("staging"), "init", A, self.start)
        with self.assertRaises(ValueError):
            transition(stage, "prepare", B, self.preview)
        with self.assertRaises(ValueError):
            transition(stage, "prepare", B, self.start)
        with self.assertRaises(ValueError):
            transition(empty("production"), "init", A, self.start)
        self.assertEqual(transition(empty("production"), "init", A, stage)["blue"], A)

    def test_no_write_on_rejection(self):
        with tempfile.TemporaryDirectory() as path:
            f = Path(path) / "dev.json"
            f.write_text(json.dumps(self.start))
            original = f.read_bytes()
            with self.assertRaises(ValueError):
                change(Path(path), "dev", "prepare", A)
            self.assertEqual(original, f.read_bytes())

    def test_rendered_routing(self):
        with self.subTest("drift can temporarily empty the EndpointSlice"):
            for empty_slice in [{"endpoints": None}, {"endpoints": []}, {}]:
                self.assertEqual(ready_names({"items": [empty_slice]}), [])
            endpoints = [{"targetRef": {"name": "a"}, "conditions": {"ready": True}},
                         {"targetRef": {"name": "b"}, "conditions": {"ready": False}}]
            slices = {"items": [{"endpoints": None}, {"endpoints": endpoints}]}
            self.assertEqual(ready_names(slices), ["a"])

        for env in ENVS:
            for active in ["blue", "green"]:
                for mode in ["preview", "canary", "stable"]:
                    v = {**self.preview, "environment": env, "active": active, "mode": mode}
                    objects = render(v)
                    self.assertEqual(len(objects), 4)
                    deps = [o["spec"] for o in objects if o["kind"] == "Deployment"]
                    services = {o["metadata"]["name"]: o["spec"] for o in objects if o["kind"] == "Service"}
                    for d in deps:
                        labels = d["template"]["metadata"]["labels"]
                        pod = d["template"]["spec"]
                        container = pod["containers"][0]
                        self.assertEqual(labels["environment"], env)
                        self.assertEqual(container["image"], v[labels["slot"]])
                        self.assertTrue(pod["securityContext"]["runAsNonRoot"])
                        self.assertFalse(pod["automountServiceAccountToken"])
                        self.assertTrue(container["securityContext"]["readOnlyRootFilesystem"])
                        self.assertEqual(container["readinessProbe"]["httpGet"]["path"], "/readyz")
                        self.assertEqual(container["ports"][0]["name"], services["probe"]["ports"][0]["targetPort"])
                    for name, svc in services.items():
                        selected = {d["template"]["metadata"]["labels"]["slot"]: d["replicas"]
                                    for d in deps if svc["selector"].items() <= d["template"]["metadata"]["labels"].items()}
                        other = "blue" if active == "green" else "green"
                        expect = {other: 1} if name == "probe-preview" else {active: 3}
                        if mode == "canary" and name == "probe":
                            expect[other] = 1
                        self.assertEqual(selected, expect)

    def test_environment_bindings(self):
        project = yaml.safe_load((ROOT / "gitops/project.yaml").read_text())["spec"]
        for env in ENVS:
            v = json.loads((ROOT / f"chart/{env}.json").read_text())
            validate(v, env)
            render(v, bool(v["blue"]))
            spec = yaml.safe_load((ROOT / f"gitops/{env}.yaml").read_text())["spec"]
            self.assertEqual(spec["project"], "delivery")
            self.assertIn(spec["destination"], project["destinations"])
            self.assertEqual(spec["destination"]["namespace"], "probe-" + env)
            self.assertIn(spec["source"]["repoURL"], project["sourceRepos"])
            self.assertEqual(spec["source"]["helm"]["valueFiles"], [env + ".json"])
            self.assertEqual(spec["source"]["path"], "chart")
            self.assertTrue(spec["syncPolicy"]["automated"]["selfHeal"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
