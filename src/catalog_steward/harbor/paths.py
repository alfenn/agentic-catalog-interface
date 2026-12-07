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
TRUSTED = PurePosixPath("/var/lib/catalog-steward/trusted")
AUDIT_NAME = "write_audit.jsonl"
HARNESS_NAME = "harness.json"

POST = PurePosixPath("/var/lib/catalog-steward/post")
POST_MANIFEST_NAME = "workspace.sha256"
POST_STAT_NAME = "workspace.stat"

PRIVATE = PurePosixPath("/private")
KEY = PRIVATE / "key.json"

VERIFIER_LOGS = PurePosixPath("/logs/verifier")
REWARD_NAME = "reward.json"
GRADE_NAME = "grade.json"
INFRA_ERROR_NAME = "infra_error.json"
BUNDLE_NAME = "bundle"

POST_FILES = "files"
START = PurePosixPath("/var/lib/catalog-steward/start")

ARTIFACTS = (str(PLAN), str(START), str(POST), str(TRUSTED))
"""Artifacts Harbor transfers from the agent container to the separate verifier."""
