"""Change one environment file. This command never contacts a cluster or pushes Git."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ENVS = ("dev", "staging", "production")
IMAGE = re.compile(r"[a-z0-9][a-z0-9.-]*(?::[0-9]+)?/[a-z0-9._/-]+@sha256:[0-9a-f]{64}")
ACTIONS = ("init", "prepare", "canary", "switch", "abort", "rollback")


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def validate(v, env):
    check(v["environment"] == env, "environment mismatch")
    check(v["active"] in ("blue", "green"), "invalid active slot")
    check(v["mode"] in ("stable", "preview", "canary"), "invalid release mode")
    check(type(v["previous"]) is bool, "previous must be boolean")
    if v["blue"] == v["green"] == "":
        check(v["mode"] == "stable" and not v["previous"], "invalid bootstrap state")
        return
    for slot in ("blue", "green"):
        check(IMAGE.fullmatch(v[slot]), "use registry/path@sha256: followed by 64 lowercase hex characters")
    check(v["mode"] == "stable" or not v["previous"], "candidate cannot be a rollback target")
    check(v["blue"] != v["green"] or (v["mode"] == "stable" and not v["previous"]), "duplicate candidate")


def transition(v, action, image=None, upstream=None):
    v = v.copy()
    env = v["environment"]
    validate(v, env)
    active = v["active"]
    other = "green" if active == "blue" else "blue"
    if action in ("init", "prepare"):
        check(image and IMAGE.fullmatch(image), "a digest-pinned image is required")
        if env != "dev":
            check(upstream is not None, "previous environment required")
            validate(upstream, ENVS[ENVS.index(env) - 1])
            check(upstream["mode"] == "stable" and upstream[upstream["active"]] == image,
                  "first make this exact image stable in the preceding environment")
        if action == "init":
            check(not v[active], "already initialized")
            v.update(blue=image, green=image)
        else:
            check(v[active] and v["mode"] == "stable", "initialize or finish the previous release first")
            check(v[active] != image, "already active")
            v.update(mode="preview", previous=False)
            v[other] = image
    else:
        check(image is None, "image only applies to init and prepare")
        check(v[active], "initialize first")
        if action == "canary":
            check(v["mode"] == "preview", "preview the candidate first")
            v["mode"] = "canary"
        elif action == "switch":
            check(v["mode"] in ("preview", "canary"), "no candidate to promote")
            v.update(active=other, mode="stable", previous=True)
        elif action == "abort":
            check(v["mode"] in ("preview", "canary"), "no candidate to abort")
            v.update(mode="stable", previous=False)
            v[other] = v[active]
        elif action == "rollback":
            check(v["mode"] == "stable" and v["previous"], "no previous stable slot, use Git history")
            v.update(active=other, previous=False)
        else:
            raise ValueError("unknown action")
    validate(v, env)
    return v


def change(directory, env, action, image):
    def read(name):
        return json.loads((directory / (name + ".json")).read_text())
    current = read(env)
    validate(current, env)
    upstream = read(ENVS[ENVS.index(env) - 1]) if env != "dev" else None
    after = transition(current, action, image, upstream)
    with tempfile.NamedTemporaryFile("w", dir=directory, delete=False) as f:
        json.dump(after, f, indent=2)
        f.write("\n")
    os.replace(f.name, directory / (env + ".json"))
    print(f"{env}  {after['mode']}  active={after['active']}  {after[after['active']]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("environment", choices=ENVS)
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("image", nargs="?")
    args = parser.parse_args()
    try:
        change(ROOT / "chart", args.environment, args.action, args.image)
    except (ValueError, KeyError, TypeError) as err:
        parser.error(str(err))
