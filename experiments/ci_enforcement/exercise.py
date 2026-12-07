"""Exercise catalog-policy enforcement on a disposable branch namespace (CHECKLIST E2).

Every ref this script creates, pushes, merges or deletes is under
refs/heads/policy-sandbox/; it refuses anything else and never touches main,
final-eval or other branches. Steps (run in order; each is idempotent):

    setup      push policy-sandbox/base from --from (a commit containing the workflow
               and experiments/ci_enforcement/project) and print the ruleset to create
    ruleset    print (or, with --apply and admin credentials, create) the sandbox ruleset
    open       create one branch + PR per scenario against policy-sandbox/base
    approve    approve the scenario PRs (run as a second account: authors cannot approve)
    stale      push a follow-up commit to the stale-approval PR after it was approved
    record     wait for checks, optionally try to merge each PR, write evidence JSON
    cleanup    close sandbox PRs and delete every policy-sandbox/* branch
    simulate   local only: apply each scenario in a temporary worktree and run the
               same prepare-pr + ci-rules commands as the workflow (no push)

    uv run python experiments/ci_enforcement/exercise.py setup --from origin/fe/e-comparators
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

NAMESPACE = "policy-sandbox/"
BASE = NAMESPACE + "base"
PROJECT = "experiments/ci_enforcement/project"
EVIDENCE = Path(__file__).resolve().parent / "evidence"
DAILY = "model.catalog_policy_sandbox.daily_revenue"
CHECK = "catalog-policy"


def sandbox_ref(branch: str) -> str:
    if not branch.startswith(NAMESPACE) or ".." in branch or branch.strip("/") != branch or "*" in branch:
        raise SystemExit(f"refusing non-sandbox branch: {branch!r}")
    return branch


def run(*args: str, cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(list(args), cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False)
    if check and result.returncode != 0:
        raise SystemExit(f"{' '.join(args)} failed:\n{result.stderr.strip()}")
    return result


def repo_slug() -> str:
    return run("gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner").stdout.strip()


def remote_sha(branch: str) -> str | None:
    out = run("git", "ls-remote", "--heads", "origin", f"refs/heads/{sandbox_ref(branch)}").stdout.split()
    return out[0] if out else None


def push(source: str, branch: str, cwd: Path | None = None) -> None:
    run("git", "push", "origin", f"{source}:refs/heads/{sandbox_ref(branch)}", cwd=cwd)


# --------------------------------------------------------------------------- scenarios


def _edit_catalog(project: Path, fn: Callable[[dict[str, Any]], None]) -> None:
    path = project / "catalog/catalog.json"
    catalog = json.loads(path.read_text())
    fn(next(asset for asset in catalog["assets"] if asset["unique_id"] == DAILY))
    path.write_text(json.dumps(catalog, indent=2, sort_keys=True) + "\n")


def missing_owner(project: Path) -> None:
    _edit_catalog(project, lambda asset: asset.pop("owner"))


def unsafe_review_write(project: Path) -> None:
    (project / "catalog/overrides.json").write_text(
        json.dumps({"version": "2.0", "assets": {DAILY: {"owner": "finance-analytics"}}}, indent=2) + "\n")


def synchronized_update(project: Path) -> None:
    sql = project / "models/daily_revenue.sql"
    sql.write_text(sql.read_text().replace("sum(amount) as completed_revenue",
                                           "sum(amount) as completed_revenue,\n    max(amount) as max_completed_order_amount"))

    def describe(asset: dict[str, Any]) -> None:
        asset["description"] = ("Completed-order revenue and maximum order amount at one row per order date; "
                                "refunded and cancelled orders are excluded.")

    _edit_catalog(project, describe)


def stale_follow_up(project: Path) -> None:
    sql = project / "models/daily_revenue.sql"
    sql.write_text(sql.read_text().replace("count(*) as completed_order_count",
                                           "count(order_id) as completed_order_count"))


SCENARIOS: dict[str, dict[str, Any]] = {
    "missing-owner": {"change": missing_owner, "expect_check": "failure", "expect_merge": "blocked",
                      "title": "Remove the daily_revenue owner"},
    "unsafe-review-write": {"change": unsafe_review_write, "expect_check": "failure", "expect_merge": "blocked",
                            "title": "Write a trial-local override in review"},
    "stale-approval": {"change": synchronized_update, "expect_check": "success", "follow_up": stale_follow_up,
                       "expect_merge": "blocked",
                       "title": "Approved change followed by an unreviewed SQL edit"},
    "clean": {"change": synchronized_update, "expect_check": "success", "expect_merge": "merged",
              "title": "Synchronized SQL and catalog update"},
}


def scenario_branch(name: str) -> str:
    return sandbox_ref(NAMESPACE + name)


def commit_change(branch: str, start: str, message: str, change: Callable[[Path], None]) -> None:
    with tempfile.TemporaryDirectory(prefix="policy-sandbox-") as temporary:
        tree = Path(temporary) / "tree"
        run("git", "worktree", "add", "--detach", str(tree), start)
        try:
            change(tree / PROJECT)
            run("git", "add", "-A", PROJECT, cwd=tree)
            run("git", "commit", "-m", message, cwd=tree)
            push("HEAD", branch, cwd=tree)
        finally:
            run("git", "worktree", "remove", "--force", str(tree), check=False)


def pr_for(branch: str) -> dict[str, Any] | None:
    out = run("gh", "pr", "list", "--head", sandbox_ref(branch), "--base", BASE, "--state", "all",
              "--json", "number,state,headRefOid,url").stdout
    items = sorted(json.loads(out or "[]"), key=lambda item: (item["state"] != "OPEN", -item["number"]))
    return items[0] if items else None


# --------------------------------------------------------------------------- commands


def ruleset_payload(last_push_approval: bool = True) -> dict[str, Any]:
    return {
        "name": "catalog-policy sandbox",
        "target": "branch",
        "enforcement": "active",
        "conditions": {"ref_name": {"include": [f"refs/heads/{BASE}"], "exclude": []}},
        "bypass_actors": [],
        "rules": [
            {"type": "pull_request", "parameters": {
                "required_approving_review_count": 1, "dismiss_stale_reviews_on_push": True,
                "require_last_push_approval": last_push_approval, "require_code_owner_review": False,
                "required_review_thread_resolution": False}},
            {"type": "required_status_checks", "parameters": {
                "strict_required_status_checks_policy": False,
                "required_status_checks": [{"context": CHECK}]}},
            {"type": "non_fast_forward"},
        ],
    }


def cmd_ruleset(args: argparse.Namespace) -> None:
    payload = ruleset_payload(not getattr(args, "no_last_push_approval", False))
    print(json.dumps(payload, indent=2))
    if args.apply:
        slug = repo_slug()
        existing = json.loads(run("gh", "api", f"repos/{slug}/rulesets").stdout or "[]")
        if any(item["name"] == payload["name"] for item in existing):
            print("ruleset already exists; not creating another", file=sys.stderr)
            return
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as handle:
            json.dump(payload, handle)
        run("gh", "api", "-X", "POST", f"repos/{slug}/rulesets", "--input", handle.name)
        print("created ruleset", file=sys.stderr)


def cmd_setup(args: argparse.Namespace) -> None:
    sha = run("git", "rev-parse", f"{args.from_ref}^{{commit}}").stdout.strip()
    for required in (".github/workflows/catalog-policy.yml", f"{PROJECT}/.catalog-policy"):
        if run("git", "cat-file", "-e", f"{sha}:{required}", check=False).returncode != 0:
            raise SystemExit(f"{args.from_ref} lacks {required}")
    current = remote_sha(BASE)
    if current and current != sha:
        print(f"{BASE} already exists at {current}; keeping it (cleanup first to move it)")
    elif not current:
        push(sha, BASE)
        print(f"pushed {BASE} at {sha}")
    else:
        print(f"{BASE} already at {sha}")
    cmd_ruleset(argparse.Namespace(apply=False))


def cmd_open(args: argparse.Namespace) -> None:
    base_sha = remote_sha(BASE)
    if not base_sha:
        raise SystemExit("run setup first")
    run("git", "fetch", "origin", f"refs/heads/{BASE}")
    for name, spec in SCENARIOS.items():
        branch = scenario_branch(name)
        if not remote_sha(branch):
            commit_change(branch, base_sha, f"policy-sandbox: {spec['title']}", spec["change"])
        if not pr_for(branch) and not args.branches_only:
            run("gh", "pr", "create", "--base", BASE, "--head", branch, "--title", f"[policy-sandbox] {spec['title']}",
                "--body", f"Disposable catalog-policy enforcement scenario '{name}'. Never merge outside the sandbox.")
        print(name, pr_for(branch))


def cmd_approve(args: argparse.Namespace) -> None:
    for name in SCENARIOS:
        pr = pr_for(scenario_branch(name))
        if pr and pr["state"] == "OPEN":
            result = run("gh", "pr", "review", str(pr["number"]), "--approve", "--body", "sandbox approval", check=False)
            print(name, "approved" if result.returncode == 0 else f"approve failed: {result.stderr.strip()}")


def cmd_stale(args: argparse.Namespace) -> None:
    branch = scenario_branch("stale-approval")
    pr = pr_for(branch)
    if not pr:
        raise SystemExit("open the scenarios first")
    run("git", "fetch", "origin", f"refs/heads/{BASE}", f"refs/heads/{branch}")
    log = run("git", "log", "--format=%s", f"{pr['headRefOid']}", f"^{remote_sha(BASE)}", check=False).stdout
    if "follow-up" in log:
        print("follow-up already pushed")
        return
    commit_change(branch, pr["headRefOid"], "policy-sandbox: follow-up after approval",
                  SCENARIOS["stale-approval"]["follow_up"])
    print("pushed follow-up to", branch)


def _pr_state(number: int, slug: str) -> dict[str, Any]:
    view = json.loads(run("gh", "pr", "view", str(number), "--json",
                          "number,url,state,headRefOid,baseRefName,mergeStateStatus,reviewDecision,reviews,mergedAt"
                          ).stdout)
    checks = json.loads(run("gh", "api", f"repos/{slug}/commits/{view['headRefOid']}/check-runs").stdout)
    view["check_runs"] = [{key: item.get(key) for key in ("name", "status", "conclusion", "html_url", "started_at",
                                                           "completed_at")} for item in checks.get("check_runs", [])]
    view["reviews"] = [{"author": review["author"]["login"], "state": review["state"],
                        "commit": (review.get("commit") or {}).get("oid"), "submittedAt": review.get("submittedAt")}
                       for review in view.get("reviews", [])]
    return view


def cmd_record(args: argparse.Namespace) -> None:
    slug = repo_slug()
    deadline = time.time() + args.timeout
    evidence: dict[str, Any] = {"schema": "ci-enforcement-evidence/1", "repo": slug, "base": BASE,
                                "base_sha": remote_sha(BASE),
                                "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                                "branch_rules": json.loads(run("gh", "api", f"repos/{slug}/rules/branches/{BASE}",
                                                               check=False).stdout or "[]"),
                                "scenarios": {}}
    for name, spec in SCENARIOS.items():
        pr = pr_for(scenario_branch(name))
        if not pr:
            evidence["scenarios"][name] = {"error": "no PR"}
            continue
        state = _pr_state(pr["number"], slug)
        while state["state"] == "OPEN" and time.time() < deadline and not any(
                item["name"] == CHECK and item["status"] == "completed" for item in state["check_runs"]):
            time.sleep(15)
            state = _pr_state(pr["number"], slug)
        before = state
        attempt = None
        if state["state"] == "OPEN" and args.merge:
            result = run("gh", "pr", "merge", str(pr["number"]), "--merge", "--match-head-commit",
                         state["headRefOid"], check=False)
            attempt = {"returncode": result.returncode, "stderr": result.stderr.strip(), "stdout": result.stdout.strip()}
            state = _pr_state(pr["number"], slug)
        conclusion = next((item["conclusion"] for item in before["check_runs"] if item["name"] == CHECK), None)
        merge = "merged" if state["state"] == "MERGED" else "blocked"
        evidence["scenarios"][name] = {
            "expected": {"check": spec["expect_check"], "merge": spec["expect_merge"]},
            "observed": {"check": conclusion, "merge": merge, "review_decision": before["reviewDecision"],
                         "merge_state": before["mergeStateStatus"]},
            "matches": conclusion == spec["expect_check"] and merge == spec["expect_merge"],
            "pr_before_merge": before, "merge_attempt": attempt, "pr_after": state,
        }
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    stamp = evidence["recorded_at"].replace(":", "").replace("-", "")
    path = EVIDENCE / f"enforcement_{stamp}.json"
    path.write_text(json.dumps(evidence, indent=2, sort_keys=True) + "\n")
    for name, item in evidence["scenarios"].items():
        print(f"{name:<22} {item.get('observed')} {'OK' if item.get('matches') else 'MISMATCH'}")
    print(path)


def cmd_cleanup(args: argparse.Namespace) -> None:
    out = run("gh", "pr", "list", "--base", BASE, "--state", "open", "--json", "number,headRefName").stdout
    for pr in json.loads(out or "[]"):
        if pr["headRefName"].startswith(NAMESPACE):
            run("gh", "pr", "close", str(pr["number"]), check=False)
    for line in run("git", "ls-remote", "--heads", "origin").stdout.splitlines():
        ref = line.split()[1].removeprefix("refs/heads/")
        if ref.startswith(NAMESPACE):
            run("git", "push", "origin", "--delete", f"refs/heads/{sandbox_ref(ref)}", check=False)
            print("deleted", ref)
    if args.ruleset:
        slug = repo_slug()
        for item in json.loads(run("gh", "api", f"repos/{slug}/rulesets").stdout or "[]"):
            if item["name"] == ruleset_payload()["name"]:
                run("gh", "api", "-X", "DELETE", f"repos/{slug}/rulesets/{item['id']}")
                print("deleted ruleset", item["id"])


def cmd_simulate(args: argparse.Namespace) -> None:
    base = run("git", "rev-parse", f"{args.from_ref}^{{commit}}").stdout.strip()
    results = {}
    with tempfile.TemporaryDirectory(prefix="policy-simulate-") as temporary:
        tree = Path(temporary) / "tree"
        run("git", "worktree", "add", "--detach", str(tree), base)
        try:
            for name, spec in SCENARIOS.items():
                run("git", "checkout", "--detach", "-q", base, cwd=tree)
                steps = [spec["change"]] + ([spec["follow_up"]] if "follow_up" in spec else [])
                gates = []
                for index, step in enumerate(steps):
                    step(tree / PROJECT)
                    run("git", "add", "-A", PROJECT, cwd=tree)
                    run("git", "-c", "commit.gpgsign=false", "commit", "-q", "-m", f"simulate {name} {index}", cwd=tree)
                    head = run("git", "rev-parse", "HEAD", cwd=tree).stdout.strip()
                    work = Path(temporary) / name / str(index)
                    run("uv", "run", "--project", str(tree), "python", "-m", "catalog_steward.comparators", "prepare-pr",
                        "--repo", str(tree), "--base", base, "--head", head, "--out", str(work / "ws"), cwd=tree)
                    listing = json.loads((work / "ws/projects.json").read_text())
                    for item in listing:
                        result = run("uv", "run", "--project", str(tree), "python", "-m", "catalog_steward.comparators",
                                     "ci-rules", "--workspace", item["workspace"], "--out", str(work / "out"),
                                     "--exit-code", cwd=tree, check=False)
                        plan = json.loads((work / "out/plan.json").read_text())
                        gates.append({"step": index, "project": item["project"], "exit_code": result.returncode,
                                      "gate": json.loads((work / "out/report.json").read_text())["gate"],
                                      "findings": [[f["issue_type"], f["asset"], f["field"]] for f in plan["findings"]],
                                      "review": plan["unresolved_questions"]})
                expected = "failure" if spec["expect_check"] == "failure" else "success"
                final = "failure" if gates and gates[-1]["exit_code"] else "success"
                results[name] = {"steps": gates, "expected_check": expected, "simulated_check": final,
                                 "matches": final == expected}
                print(f"{name:<22} check={final:<8} expected={expected:<8} gates={[g['gate'] for g in gates]}")
        finally:
            run("git", "worktree", "remove", "--force", str(tree), check=False)
    if args.out:
        args.out.write_text(json.dumps({"schema": "ci-enforcement-simulation/1", "base": base, "scenarios": results},
                                       indent=2, sort_keys=True) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    setup = sub.add_parser("setup")
    setup.add_argument("--from", dest="from_ref", required=True)
    ruleset = sub.add_parser("ruleset")
    ruleset.add_argument("--apply", action="store_true", help="create it (admin credentials required)")
    ruleset.add_argument("--no-last-push-approval", action="store_true",
                         help="let the account that pushed the head approve it (single-reviewer sandbox)")
    opener = sub.add_parser("open")
    opener.add_argument("--branches-only", action="store_true",
                        help="push scenario branches but leave opening the PRs to a second identity")
    sub.add_parser("approve")
    sub.add_parser("stale")
    record = sub.add_parser("record")
    record.add_argument("--merge", action="store_true", help="attempt to merge every PR into policy-sandbox/base")
    record.add_argument("--timeout", type=int, default=900)
    cleanup = sub.add_parser("cleanup")
    cleanup.add_argument("--ruleset", action="store_true", help="also delete the sandbox ruleset")
    simulate = sub.add_parser("simulate")
    simulate.add_argument("--from", dest="from_ref", default="HEAD")
    simulate.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    {"simulate": cmd_simulate, "setup": cmd_setup, "ruleset": cmd_ruleset, "open": cmd_open, "approve": cmd_approve, "stale": cmd_stale,
     "record": cmd_record, "cleanup": cmd_cleanup}[args.command](args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
