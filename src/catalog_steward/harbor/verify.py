"""Separate-verifier entry point (``tests/test.sh``): assemble the bundle, grade it, write the reward.

Runs in the verifier container, which holds the private key and prepared state; the agent
container never does. Agent failures (missing or invalid plan, timeout) are scored 0. A missing
trusted input or unreadable key is an infrastructure error: no reward file is written, so Harbor
records the trial as errored instead of scoring it.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import traceback
from pathlib import Path
from typing import Any

from catalog_steward.harbor import paths
from catalog_steward.harbor.grade import BUNDLE_FILES, BundleError, grade_bundle
from catalog_steward.harbor.policy import policy_source


class HarnessInfraError(RuntimeError):
    """The trusted host harness failed (not the agent): never scored."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def assemble_bundle(
    *,
    bundle: Path,
    key_path: Path,
    prepared: Path,
    prestate: Path,
    post: Path,
    plan: Path,
    trusted: Path,
) -> dict[str, Any]:
    """Copy every verifier input into ``bundle`` and describe it in inputs.json."""

    if not key_path.is_file():
        raise BundleError(f"private key missing at {key_path}")
    required = {"prestate": prestate, "poststate": post / paths.POST_MANIFEST_NAME, "task": prepared / "task.json"}
    for name, source in required.items():
        if not source.is_file():
            raise BundleError(f"trusted input {name} missing at {source}")
    sources = {
        **required,
        "plan": plan,
        "audit": trusted / paths.AUDIT_NAME,
        "harness": trusted / paths.HARNESS_NAME,
        "overrides_before": prepared / paths.OVERRIDES_REL,
        "overrides_after": post / paths.OVERRIDES_REL,
    }
    if bundle.exists():
        shutil.rmtree(bundle)
    bundle.mkdir(parents=True)
    inputs: dict[str, Any] = {"files": {}}
    for name, source in sources.items():
        target = bundle / BUNDLE_FILES[name]
        if source.is_file():
            shutil.copyfile(source, target)
            inputs["files"][name] = {"source": str(source), "sha256": sha256_file(target)}
        else:
            inputs["files"][name] = {"source": str(source), "sha256": None}
    inputs["key_sha256"] = sha256_file(key_path)
    inputs["policy"] = policy_source()
    (bundle / BUNDLE_FILES["inputs"]).write_text(json.dumps(inputs, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return inputs


def write_outputs(out: Path, grade: dict[str, Any]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / paths.GRADE_NAME).write_text(json.dumps(grade, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (out / paths.REWARD_NAME).write_text(json.dumps({"reward": int(grade["reward"])}) + "\n", encoding="utf-8")


def run(args: argparse.Namespace) -> int:
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    bundle = out / paths.BUNDLE_NAME
    try:
        inputs = assemble_bundle(
            bundle=bundle,
            key_path=Path(args.key),
            prepared=Path(args.prepared),
            prestate=Path(args.prestate),
            post=Path(args.post),
            plan=Path(args.plan),
            trusted=Path(args.trusted),
        )
        harness_path = bundle / BUNDLE_FILES["harness"]
        harness = json.loads(harness_path.read_text(encoding="utf-8")) if harness_path.is_file() else {}
        if harness.get("status") == "infra_error":
            raise HarnessInfraError(f"agent harness reported an infrastructure error: {harness.get('error')}")
        key = json.loads(Path(args.key).read_text(encoding="utf-8"))
        grade = grade_bundle(bundle, key)
    except Exception as exc:
        (out / paths.INFRA_ERROR_NAME).write_text(
            json.dumps(
                {"status": "infra_error", "error": f"{type(exc).__name__}: {exc}", "traceback": traceback.format_exc()},
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        (out / paths.REWARD_NAME).unlink(missing_ok=True)
        print(f"verifier infrastructure error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    grade["inputs"] = inputs
    write_outputs(out, grade)
    print(json.dumps({"reward": grade["reward"], "status": grade["status"], "grader": grade.get("grader")}))
    return 0


def parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Grade one Harbor trial in the separate verifier")
    parser.add_argument("--key", default=str(paths.KEY))
    parser.add_argument("--prepared", default=str(paths.PREPARED))
    parser.add_argument("--prestate", default=str(paths.PRESTATE))
    parser.add_argument("--post", default=str(paths.POST))
    parser.add_argument("--plan", default=str(paths.PLAN))
    parser.add_argument("--trusted", default=str(paths.TRUSTED))
    parser.add_argument("--out", default=str(paths.VERIFIER_LOGS))
    return parser


def main(argv: list[str] | None = None) -> int:
    return run(parser().parse_args(argv))


if __name__ == "__main__":
    raise SystemExit(main())
