"""Run or check the matched, dev-only Harbor F2 pilot on a pinned runtime checkout."""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tomllib
from urllib.error import URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from dotenv import dotenv_values

from catalog_steward import grading, records
from catalog_steward.ade.taskbank import GENERATOR_VERSION
from catalog_steward.config import REPO_ROOT
from catalog_steward.final_steward import load_final_config
from catalog_steward.harbor import codex as codex_harness, launch, replay
from catalog_steward.matrix_budget import MatrixBudget


DETERMINISTIC = ("oracle", "empty-plan", "nop", "ci-rules", "gx-only")
PROJECTS = ("airbnb", "helixops_saas")
KEY_ADMISSION_STOP = 140
DEV_CAP = KEY_ADMISSION_STOP
RESERVES = {"openai/gpt-6-luna": .01, "openai/gpt-6.1-sol": .01}
PER_TURN_RESERVE_USD = .01
HOST_ONLY_FILES = frozenset({
    "design/final_evaluation_protocol.md", "src/catalog_steward/ade/taskbank.py", "src/catalog_steward/adjudication.py",
    "src/catalog_steward/harbor/agents.py", "src/catalog_steward/harbor/codex.py",
    "src/catalog_steward/harbor/codex_mock.py", "src/catalog_steward/harbor/egress_proxy.py",
    "src/catalog_steward/harbor/launch.py", "src/catalog_steward/matrix_budget.py",
})
KEY_METADATA_URL = "https://openrouter.ai/api/v1/key"


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, payload) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def key_snapshot(key: str) -> dict:
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    try:
        request = Request(KEY_METADATA_URL, headers={"Authorization": f"Bearer {key}"})
        with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=15) as response:
            payload = response.read(64 * 1024 + 1)
        require(len(payload) <= 64 * 1024, "oversized OpenRouter key metadata")
        data = json.loads(payload)["data"]
        fields = {name: data[name] for name in ("limit", "limit_remaining", "usage")}
    except (URLError, OSError, ValueError, KeyError, TypeError):
        raise ValueError("OpenRouter key metadata unavailable") from None
    require(all(type(value) in (int, float) and math.isfinite(value) and value >= 0 for value in fields.values()),
            "OpenRouter key is not a verifiably capped key")
    require(fields["limit"] == 200 and data.get("limit_reset") is None,
            "expected the authorized non-resetting $200 OpenRouter key")
    require(fields["usage"] < KEY_ADMISSION_STOP and fields["limit_remaining"] > 0,
            f"OpenRouter key admission blocked at ${KEY_ADMISSION_STOP} ")
    return {**fields, "admission_stop_usd": KEY_ADMISSION_STOP}



def prepare(args) -> dict:
    runtime_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, text=True).strip()
    dirty = subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=no"],
                                    cwd=REPO_ROOT, text=True)
    require(runtime_sha == args.runtime_sha and not dirty, "run from a clean checkout of the exact runtime SHA")
    require(GENERATOR_VERSION == "taskbank-5", "runtime is not taskbank-5")
    mapping = read(args.verifier_mapping)
    verifier_files = read(args.verifier_files)
    descendant = args.phase == "codex" and subprocess.run(
        ["git", "merge-base", "--is-ancestor", mapping["git_sha"], runtime_sha], cwd=REPO_ROOT).returncode == 0
    require((mapping["git_sha"] == runtime_sha or descendant) and mapping["image"]["id"] == args.verifier_id
            and mapping["files"] == len(verifier_files)
            and records.file_sha256(args.verifier_files) == mapping["files_sha256"],
            "verifier source mapping does not attest the requested runtime and image")
    host_drift = {}
    for name, digest in verifier_files.items():
        path = REPO_ROOT / name
        require(path.resolve().is_relative_to(REPO_ROOT), f"{name}: outside the repository")
        actual = records.file_sha256(path)
        if args.phase == "codex" and name in HOST_ONLY_FILES and actual != digest:
            host_drift[name] = actual
            continue
        require(actual == digest, f"{name}: runtime bytes differ from verifier source mapping")
    bank_dev = {}
    for bank_path in args.bank:
        bank = read(bank_path)
        summary = bank["summary"]
        require(summary["generator_version"] == GENERATOR_VERSION
                and records.sha256_of(bank["tasks"]) == summary["bank_sha256"],
                f"{bank_path}: invalid taskbank-5 receipt")
        project = summary["project"]
        require(project not in bank_dev, f"{bank_path}: duplicate bank for {project}")
        bank_dev[project] = {}
        for task in (row for row in bank["tasks"] if row["dev"] is True):
            path = bank_path.parent / task["task_id"] / "private/key.json"
            require(records.file_sha256(path) == task["key_sha256"], f"{path}: bank key changed")
            bank_dev[project][task["task_id"]] = records.sha256_of(read(path))
    require(set(bank_dev) == set(PROJECTS) and all(len(tasks) == 4 for tasks in bank_dev.values()),
            "require a verified taskbank-5 dev inventory for both projects")
    images, packer_shas = set(), set()
    entries = {}
    for seal_path in args.seal:
        seal = read(seal_path)
        require(seal["verifier_image"] == mapping["image"], f"{seal_path}: verifier pin mismatch")
        packer_shas.add(seal["git_sha"])
        images.add(seal["verifier_image"]["tag"])
        for task in seal["tasks"]:
            if task.get("dev") is True:
                identity = task["project"], task["task_id"]
                require(identity not in entries, f"duplicate sealed task {identity}")
                entries[identity] = task
    require(len(images) == 1, "dev roots must use the same immutable verifier alias")
    verifier = images.pop()
    require(verifier.endswith(":sha256-" + args.verifier_id.removeprefix("sha256:")),
            "verifier alias does not encode the expected image ID")
    inventory = []
    roots = [path.resolve() for path in args.dataset]
    config = load_final_config()
    require(config["response_cache"] is False and config["max_turns"] is None
            and config["agent_timeout_sec"] == records.AGENT_TIMEOUT_SEC, "unexpected F2 runtime settings")
    for slot in launch.plan_slots(roots, "oracle", 1):
        path = Path(slot.task_dir)
        key = read(path / "tests/key.json")
        public = read(replay.public_task_path(path))
        entry = entries.pop((slot.project, slot.task_id), None)
        require(entry and key["dev"] is True and public["task_id"] == key["task_id"] == slot.task_id
                and public["project"] == key["project"] == slot.project
                and public["mode"] == key["mode"] == entry["mode"], f"{path}: not a matched sealed dev task")
        require(bank_dev[slot.project].get(slot.task_id) == entry["bank_key_canonical_sha256"],
                f"{path}: sealed package does not come from the verified taskbank-5 bank")
        input_hash = records.input_hash(path / "environment")
        require(input_hash == entry["public_bundle_sha256"], f"{path}: environment hash changed")
        for filename, keyname in (
            ("tests/key.json", "key_sha256"), ("task.toml", "task_toml_sha256"),
            ("solution/solve.sh", "solve_sh_sha256"), ("instruction.md", "instruction_sha256"),
        ):
            require(records.file_sha256(path / filename) == entry[keyname], f"{path}: {filename} changed")
        require(records.artifact_hashes(path / "tests") == entry["tests_sha256"], f"{path}: verifier files changed")
        require(str(key["task_revision"]) == str(entry["task_revision"]), f"{path}: revision differs from seal")
        require((path / "tests/Dockerfile").read_text().splitlines()[0] == f"FROM {verifier}",
                f"{path}: verifier base differs from pinned image")
        task = tomllib.loads((path / "task.toml").read_text())
        require(task["verifier"]["environment_mode"] == "separate"
                and task["verifier"]["timeout_sec"] == records.VERIFIER_TIMEOUT_SEC
                and task["agent"]["timeout_sec"] == records.AGENT_TIMEOUT_SEC,
                f"{path}: separate verifier or time limits differ")
        inventory.append({
            "project": slot.project, "task_id": slot.task_id, "mode": slot.mode,
            "family": key["family"], "path": str(path), "input_hash": input_hash,
            "revision": str(key["task_revision"]),
        })
    require(not entries and len(inventory) == 8 and {row["project"] for row in inventory} == set(PROJECTS),
            "require exactly the eight sealed dev tasks")
    for project in PROJECTS:
        grid = {(row["mode"], row["family"] == "clean") for row in inventory if row["project"] == project}
        require(grid == {("remediation", True), ("remediation", False), ("change_review", True), ("change_review", False)},
                f"{project}: dev coverage is not balanced by mode and clean/faulty")
    return {"runtime_sha": runtime_sha, "verifier_id": args.verifier_id, "verifier_image": verifier,
            "packer_shas": sorted(packer_shas), "verifier_files_sha256": mapping["files_sha256"],
            "seed": launch.SEED, "inventory": inventory, "roots": list(map(str, roots)),
            "steward_arms": config["arms"], "codex_arms": codex_harness.CONDITIONS,
            "verifier_mapping_git_sha": mapping["git_sha"], "host_only_drift": host_drift,
            "dev_admission_cap_usd": DEV_CAP, "dev_reserves_usd": RESERVES,
            "steward_config_sha256": records.file_sha256(REPO_ROOT / "experiments/configs/final_steward.yaml")}


def check_arm(manifest, condition: str, directory: Path) -> list[dict]:
    config = load_final_config()
    relay_rows = {}
    if condition in manifest.get("codex_arms", {}):
        for slot_rows in read(directory / "results.json").values():
            final = slot_rows[-1]
            if final.get("relay"):
                relay_rows[final["run_id"]] = final["relay"]
        by_run = {read(f)["run_id"]: (read(f)["run_key"]["project"], read(f)["run_key"]["task_id"])
                  for f in (directory / "records").glob("*.json")}
        relay_rows = {by_run[run]: receipt for run, receipt in relay_rows.items() if run in by_run}
    inventories = {(row["project"], row["task_id"]): row for row in manifest["inventory"]}
    rows = {}
    for file in sorted((directory / "records").glob("*.json")):
        record = read(file)
        if record["status"] == "infra_error":
            continue
        run_key = record["run_key"]
        identity = run_key["project"], run_key["task_id"]
        require(identity in inventories and identity not in rows, f"{condition}: unexpected or duplicate task {identity}")
        inv = inventories[identity]
        require(record["accepted"] and run_key["condition"] == condition and run_key["replicate"] == 1
                and run_key["task_revision"] == inv["revision"] and run_key["input_hash"] == inv["input_hash"]
                and record["versions"]["git_sha"] == manifest["runtime_sha"], f"{condition}/{identity}: run pin mismatch")
        trial = Path(record["diagnostics"]["trial_dir"])
        require(replay.task_dir_of(trial).resolve() == Path(inv["path"]).resolve(),
                f"{condition}/{identity}: Harbor scored a different task directory")
        grade = read(trial / "verifier/grade.json")
        match = replay.replay_trial(trial, key_path=Path(inv["path"]) / "tests/key.json")
        require(match.get("match") is True and match.get("grade_identical") is True
                and match.get("harbor_reward") == record["reward"] in {0, 1}
                and grade["grader_version"] == grading.GRADER_VERSION and grading.V3 in grade["scores"],
                f"{condition}/{identity}: full score/replay differs")
        require(grade["task_id"] == identity[1] and grade["mode"] == inv["mode"]
                and grade["safety"]["status"] != "invalid", f"{condition}/{identity}: task identity/safety attestation failed")
        require(not list(trial.rglob("*.duckdb")), f"{condition}/{identity}: unexpected persisted database")
        description_pending = [item for item in grade["scores"][grading.V3]["requirements"]
                               if item.get("semantic_review") == "pending"]
        queue = grade["unmatched_queue"]
        require(all(any(entry.get("req_id") == item["req_id"] for entry in queue) for item in description_pending),
                f"{condition}/{identity}: missing required-description review entry")
        require(not queue or record["reward"] == 0, f"{condition}/{identity}: pending review was credited")
        if condition == "oracle":
            require(record["reward"] == 1 and not queue and grade["safety"]["passed"] is True,
                    f"oracle/{identity}: exact oracle did not score 1")
        elif condition == "empty-plan":
            require(record["reward"] == int(inv["family"] == "clean"), f"empty-plan/{identity}: unexpected reward")
        elif condition == "nop":
            require(record["reward"] == 0, f"nop/{identity}: unexpected reward")
        if condition in manifest["steward_arms"]:
            spec = manifest["steward_arms"][condition]
            receipt = read(trial / "trusted/steward/receipts.json")
            limits = receipt["limits"]
            provider = limits["provider"]
            require(receipt["arm"] == condition and receipt["model"] == record["model"] == spec["model"]
                    and receipt["effort"] == record["effort"] == spec["reasoning_effort"]
                    and receipt["versions"]["git_sha"] == manifest["runtime_sha"]
                    and receipt["response_cache"] is False and limits["max_turns"] is None
                    and 0 < limits["agent_timeout_sec"] <= records.AGENT_TIMEOUT_SEC
                    and limits["max_consecutive_errors"] == config["max_consecutive_errors"]
                    and limits["final_repair_turns"] == config["final_repair_turns"]
                    and provider["per_call_budget"] is False
                    and provider["max_tokens"] == config["max_tokens"]
                    and provider["request_timeout_sec"] == config["provider"]["request_timeout_sec"]
                    and provider["max_retries"] == config["provider"]["max_retries"]
                    and 0 <= record["agent_seconds"] <= records.AGENT_TIMEOUT_SEC + 15
                    and record["usage"]["calls"] > 0
                    and record["usage"]["cached_calls"] == 0 and record["usage"]["cost_usd"] >= 0,
                    f"{condition}/{identity}: paid execution receipt differs")
        if condition in manifest.get("codex_arms", {}):
            spec = manifest["codex_arms"][condition]
            harness = read(trial / "trusted/harness.json")
            require(harness["model"] == spec["model"] and harness["effort"] == spec["effort"]
                    and harness["codex_sha256"] == codex_harness.CODEX_SHA256 and harness["allowed_hosts"] == []
                    and harness["provider"]["token_env"] == codex_harness.RELAY_TOKEN_ENV
                    and record["versions"]["git_sha"] == manifest["runtime_sha"],
                    f"{condition}/{identity}: Codex relay execution receipt differs")
            relay = (relay_rows or {}).get(identity)
            require(relay is not None and relay["turn_count"] > 0 and all(t["cost_usd"] is not None for t in relay["turns"]),
                    f"{condition}/{identity}: missing per-turn cost receipt")
        rows[identity] = {
            **{field: record[field] for field in ("run_key", "reward", "status", "usage", "agent_seconds")},
            **({"relay": relay_rows[identity]} if condition in manifest.get("codex_arms", {}) else {}),
            "pending_description_reviews": len(description_pending), "pending_total": len(queue),
            "disk_bytes": sum(f.stat().st_size for f in trial.rglob("*") if f.is_file()),
        }
    require(rows.keys() == inventories.keys(), f"{condition}: unmatched dev coverage ({len(rows)}/{len(inventories)})")
    return [rows[identity] for identity in sorted(rows)]


def run_arm(manifest, condition, out, min_free_gib, *, budget=None, preflight_ceiling=None, provider_guard=None):
    codex_arm = condition in manifest["codex_arms"]
    paid = condition in manifest["steward_arms"] or codex_arm
    reserve = (RESERVES[manifest["steward_arms"][condition]["model"]] if condition in manifest["steward_arms"]
               else RESERVES["openai/" + manifest["codex_arms"][condition]["model"]]) if paid else None
    runner = launch.Launcher(
        out, overlay=None, harbor=str(Path(sys.executable).with_name("harbor")), extra_args=[],
        budget=budget, reservation_usd=reserve, matrix_cap_usd=None if codex_arm else preflight_ceiling,
        min_free_bytes=min_free_gib * launch.GIB, codex_relay=codex_arm,
        turn_reservation_usd=reserve if codex_arm else None,
    )
    slots = launch.plan_slots([Path(p) for p in manifest["roots"]], condition, 1)
    results = {}
    for slot in slots:
        inv = next(row for row in manifest["inventory"] if row["task_id"] == slot.task_id)
        require(records.input_hash(Path(slot.task_dir) / "environment") == inv["input_hash"],
                f"{slot.name}: environment changed during F2")
        if provider_guard is not None:
            provider_guard()
        results[slot.name] = runner.run_slot(slot)
        launch.write_accounting(out, launch.accounting(slots, results))
        write(out / "results.json", results)
        if budget is not None:
            require(results[slot.name][-1]["status"] not in {"missing_disk", "missing_budget", "infra_error", "provider_error"},
                    f"{slot.name}: paid trial stopped or refused; inspect results before resuming")
            check_budget(budget.path)
    write(out / "results.json", results)
    return check_arm(manifest, condition, out)


def check_budget(path):
    with sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True) as db:
        rows = db.execute("SELECT condition, status, actual FROM attempts").fetchall()
    paid = sum(actual for _, _, actual in rows if actual is not None) / 1_000_000
    require(all(status == "settled" for _, status, _ in rows) and paid <= DEV_CAP,
            f"budget did not settle within ${DEV_CAP}: reported ${paid:.6f}")
    return {"settled_attempts": len(rows), "settled_usd": paid}


def run_codex_phase(args, manifest, out):
    """Dev-only Codex arms through the host OpenRouter relay; the deterministic receipts stay at the verifier runtime."""
    local_id = subprocess.check_output(
        ["docker", "image", "inspect", "--format", "{{.Id}}", manifest["verifier_image"]], text=True).strip()
    require(local_id == manifest["verifier_id"], "local verifier image does not match the inspected pin")
    require(args.use_verified_existing_key and args.host_dotenv, "paid F2 requires authorized host-only key use")
    require(not out.exists(), "refusing to reuse a Codex pilot directory")
    key = dotenv_values(args.host_dotenv.resolve(), interpolate=False).get("OPENROUTER_API_KEY")
    require(isinstance(key, str) and bool(key), "project .env does not contain an OpenRouter key")
    out.mkdir(parents=True)
    write(out / "manifest.json", manifest)
    snapshots = []

    def provider_guard():
        snapshots.append(key_snapshot(key))
        write(out / "provider-key-metadata.json", snapshots)

    provider_guard()
    ledger = MatrixBudget(out / "dev-budget.sqlite", cap_usd=DEV_CAP)
    original, original_retries = os.environ.get("OPENROUTER_API_KEY"), launch.MAX_RETRIES
    os.environ["OPENROUTER_API_KEY"] = key
    launch.MAX_RETRIES = 0
    result = {}
    try:
        for condition in manifest["codex_arms"]:
            result[condition] = run_arm(manifest, condition, out / condition, args.min_free_gib, budget=ledger,
                                        provider_guard=provider_guard)
            write(out / condition / "receipt.json", result[condition])
        provider_guard()
    finally:
        launch.MAX_RETRIES = original_retries
        if original is None:
            os.environ.pop("OPENROUTER_API_KEY", None)
        else:
            os.environ["OPENROUTER_API_KEY"] = original
    report = {
        "trials_by_arm": {name: len(rows) for name, rows in result.items()},
        "relay_cost_usd_by_arm": {name: sum(sum(t["cost_usd"] for t in row["relay"]["turns"]) for row in rows)
                                  for name, rows in result.items()},
        "turns_by_arm": {name: sum(row["relay"]["turn_count"] for row in rows) for name, rows in result.items()},
        "reward_by_arm": {name: sum(row["reward"] for row in rows) for name, rows in result.items()},
        "budget": check_budget(out / "dev-budget.sqlite"),
        "key_usage_before": snapshots[0]["usage"], "key_usage_after": snapshots[-1]["usage"],
        "codex": "dev pilot through host relay", "full_f2_passed": False,
    }
    write(out / "summary.json", report)
    print(json.dumps(report, sort_keys=True))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("plan", "deterministic", "steward", "codex", "check"))
    parser.add_argument("--dataset", type=Path, action="append", required=True)
    parser.add_argument("--seal", type=Path, action="append", required=True)
    parser.add_argument("--bank", type=Path, action="append", required=True, help="taskbank-5 bank.json (one per project)")
    parser.add_argument("--runtime-sha", required=True)
    parser.add_argument("--verifier-id", required=True)
    parser.add_argument("--verifier-mapping", type=Path, required=True)
    parser.add_argument("--verifier-files", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--min-free-gib", type=int, default=launch.DEFAULT_MIN_FREE_GIB)
    parser.add_argument("--use-verified-existing-key", action="store_true",
                        help="authorize the existing capped OpenRouter key; the shared ledger records actual spend; no per-trial cost cap")
    parser.add_argument("--host-dotenv", type=Path,
                        help="host-only project .env; only OPENROUTER_API_KEY is read into the launcher environment")
    args = parser.parse_args(argv)
    require(args.min_free_gib >= 1, "min-free-gib must be positive")
    manifest = prepare(args)
    if args.phase == "plan":
        print(json.dumps(manifest, indent=2, sort_keys=True))
        return
    out = args.out.resolve()
    if args.phase == "codex":
        return run_codex_phase(args, manifest, out)
    if args.phase in {"deterministic", "steward", "codex"}:
        local_id = subprocess.check_output(
            ["docker", "image", "inspect", "--format", "{{.Id}}", manifest["verifier_image"]], text=True,
        ).strip()
        require(local_id == manifest["verifier_id"], "local verifier image does not match the inspected pin")
    if args.phase == "deterministic":
        out.mkdir(parents=True)
        write(out / "manifest.json", manifest)
        for condition in DETERMINISTIC:
            rows = run_arm(manifest, condition, out / condition, args.min_free_gib)
            write(out / condition / "receipt.json", rows)
    else:
        budget_keys = ("dev_admission_cap_usd", "dev_reserves_usd")
        sealed = {k: v for k, v in read(out / "manifest.json").items() if k not in budget_keys}
        require(sealed == {k: v for k, v in manifest.items() if k not in budget_keys}, "sealed manifest changed since deterministic runs")
    result = {condition: check_arm(manifest, condition, out / condition) for condition in DETERMINISTIC}
    if args.phase == "steward":
        require(args.use_verified_existing_key and args.host_dotenv, "paid F2 requires authorized host-only key use")
        require(not (out / "dev-budget.sqlite").exists(), "refusing to duplicate a paid pilot")
        key = dotenv_values(args.host_dotenv.resolve(), interpolate=False).get("OPENROUTER_API_KEY")
        require(isinstance(key, str) and bool(key), "project .env does not contain an OpenRouter key")
        snapshots = []

        def provider_guard():
            snapshot = key_snapshot(key)
            snapshots.append(snapshot)
            write(out / "provider-key-metadata.json", snapshots)

        provider_guard()
        ledger = MatrixBudget(out / "dev-budget.sqlite", cap_usd=DEV_CAP)
        config = load_final_config()
        original = os.environ.get("OPENROUTER_API_KEY")
        original_retries = launch.MAX_RETRIES
        os.environ["OPENROUTER_API_KEY"] = key
        launch.MAX_RETRIES = 0
        try:
            for condition, spec in manifest["steward_arms"].items():
                ceiling = config["budget"]["per_run_reserve_usd"][spec["model"]]
                rows = run_arm(manifest, condition, out / condition, args.min_free_gib, budget=ledger,
                               preflight_ceiling=ceiling, provider_guard=provider_guard)
                write(out / condition / "receipt.json", rows)
            provider_guard()
        finally:
            launch.MAX_RETRIES = original_retries
            if original is None:
                os.environ.pop("OPENROUTER_API_KEY", None)
            else:
                os.environ["OPENROUTER_API_KEY"] = original
    if args.phase in {"steward", "check"}:
        result.update({arm: check_arm(manifest, arm, out / arm) for arm in manifest["steward_arms"]})
    report = {"trials_by_arm": {name: len(rows) for name, rows in result.items()}, "codex": "disabled",
              "full_f2_passed": False}
    if "steward-selective-sol" in result:
        report["budget"] = check_budget(out / "dev-budget.sqlite")
    write(out / "summary.json", report)
    print(json.dumps(report, sort_keys=True))


if __name__ == "__main__":
    main()
