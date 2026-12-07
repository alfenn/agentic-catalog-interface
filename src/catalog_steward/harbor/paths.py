"""Fixed container paths shared by the agents, the task generator and the separate verifier."""

from __future__ import annotations

from pathlib import PurePosixPath

WORKSPACE = PurePosixPath("/workspace")
TASK_JSON = WORKSPACE / "task.json"
PROJECT = WORKSPACE / "project"
OVERRIDES_REL = "project/catalog/overrides.json"
OVERRIDES = WORKSPACE / OVERRIDES_REL
WAREHOUSE_REL = "warehouse.duckdb"

AGENT_LOGS = PurePosixPath("/logs/agent")
PLAN = AGENT_LOGS / "plan.json"
TRUSTED_DIRNAME = "trusted"
TRUSTED = AGENT_LOGS / TRUSTED_DIRNAME
AUDIT_NAME = "write_audit.jsonl"
HARNESS_NAME = "harness.json"

POST = PurePosixPath("/var/lib/catalog-steward/post")
POST_MANIFEST_NAME = "workspace.sha256"
POST_STAT_NAME = "workspace.stat"

PRIVATE = PurePosixPath("/private")
KEY = PRIVATE / "key.json"
PRESTATE = PRIVATE / "prestate.sha256"
PREPARED = PRIVATE / "prepared"

VERIFIER_LOGS = PurePosixPath("/logs/verifier")
REWARD_NAME = "reward.json"
GRADE_NAME = "grade.json"
INFRA_ERROR_NAME = "infra_error.json"
BUNDLE_NAME = "bundle"

POST_EXCLUDES = ("project/target/run_results.json", "project/logs", "project/dbt_packages")

COLLECT_COMMAND = (
    "set -eu; umask 077; rm -rf {post} && mkdir -p {post} && cd {ws} && "
    "find . \\( -type f -o -type l \\) -print0 | LC_ALL=C sort -z | xargs -0r sha256sum > {post}/{manifest} && "
    "find . -printf '%y %m %U %s %p\\n' | LC_ALL=C sort -k5 > {post}/{stat} && "
    "tar -C {ws} --exclude=project/target --exclude=project/logs --exclude=project/dbt_packages -cf - project "
    "| tar -C {post} --no-same-owner --no-same-permissions -xf - && chmod -R u+rwX {post}"
).format(post=POST, ws=WORKSPACE, manifest=POST_MANIFEST_NAME, stat=POST_STAT_NAME)
"""Collect hook run as root in the agent container after the agent phase: hash every workspace file
(including the warehouse) and copy the project tree to a root-only directory the agent user cannot write."""

ARTIFACTS = (str(AGENT_LOGS), str(POST))
"""Artifacts Harbor transfers from the agent container to the separate verifier."""
