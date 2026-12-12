"""D3: no turn ceiling in the final config; the frozen midway path keeps its 12 turns."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from catalog_steward.agent import AgentConfig, AgentSession, parse_max_turns
from catalog_steward.codex_baseline import codex_command
from catalog_steward.config import REPO_ROOT
from catalog_steward.evaluation import load_config as load_midway_config
from catalog_steward.final_steward import codex_final_config, load_final_config, run_steward_arm
from catalog_steward.llm import ScriptedLM
from catalog_steward.protocol import format_final, format_tool_call
from tests.fixture_tools import make_fixture_tools
from tests.final.support import call, evidence_ids, final, final_workspace, finding, plan, uid


def test_parse_max_turns_keeps_null_unlimited() -> None:
    assert parse_max_turns(None) is None
    assert parse_max_turns(yaml.safe_load("max_turns: null")["max_turns"]) is None
    assert parse_max_turns(12) == 12
    for bad in (0, -1, "12", 12.0, True):
        with pytest.raises(ValueError):
            parse_max_turns(bad)


def test_unlimited_session_runs_25_tool_rounds_then_repair_then_final() -> None:
    def reject_first(text: str):
        return None if text == "ok" else "bad plan"

    script = [format_tool_call("echo", {"text": str(i)}) for i in range(25)]
    script += [format_final("bad"), format_final("ok")]
    model = ScriptedLM(script)

    result = AgentSession(
        model, make_fixture_tools().tools, AgentConfig(max_turns=None), final_validator=reject_first
    ).send("Plan.")

    assert result.status == "done"
    assert result.text == "ok"
    assert result.tool_rounds == 25
    assert result.repair_used is True
    assert result.turns == 27
    assert len(model.calls) == 27


def test_repair_does_not_spend_a_regular_turn_under_a_finite_limit() -> None:
    model = ScriptedLM([format_tool_call("echo", {"text": "a"}), format_final("bad"), format_final("ok")])
    result = AgentSession(
        model,
        make_fixture_tools().tools,
        AgentConfig(max_turns=2),
        final_validator=lambda text: None if text == "ok" else "bad",
    ).send("Plan.")
    assert result.status == "done" and result.text == "ok"


def test_final_config_has_no_turn_cap_and_one_shared_agent_cap() -> None:
    config = load_final_config()
    assert config["max_turns"] is None
    assert config["agent_timeout_sec"] == 1800
    assert config["response_cache"] is False
    assert config["frozen"] is False
    codex = codex_final_config(config)
    assert codex["timeout_seconds"] == config["agent_timeout_sec"]
    assert codex["max_turns"] is None
    assert set(codex["conditions"]) == {"codex-luna", "codex-sol"}
    assert set(config["arms"]) == {
        "steward-eager-luna",
        "steward-toolsonly-luna",
        "steward-selective-luna",
        "steward-selective-sol",
        "steward-eager-sol",
        "steward-toolsonly-sol",
    }
    assert {arm["model"] for arm in config["arms"].values()} == {"openai/gpt-6-luna", "openai/gpt-6.1-sol"}


def test_midway_config_stays_frozen_at_12_turns() -> None:
    config = load_midway_config()
    assert config["frozen"] is True
    assert config["max_turns"] == 12
    assert parse_max_turns(config["max_turns"]) == 12


def test_codex_argv_has_no_turn_or_hidden_cap() -> None:
    config = codex_final_config()
    for condition in config["conditions"]:
        argv = codex_command(
            "codex", config, condition, schema_path=Path("s.json"), final_path=Path("f.json"), workspace=Path("w")
        )
        joined = " ".join(argv).lower()
        assert "turn" not in joined
        assert "max" not in joined
        assert "timeout" not in joined
    raw = (REPO_ROOT / "experiments/configs/codex_baseline_v1.yaml").read_text(encoding="utf-8")
    assert "turn" not in raw.split("conditions:")[0].lower().replace("# ", "")


def test_steward_arm_completes_25_rounds_repair_and_final(episode_cache: Path, tmp_path: Path) -> None:
    workspace = final_workspace("rem_daily_revenue_missing_owner", episode_cache, tmp_path / "ws")
    target = uid("daily_revenue")
    reads = [call("get_catalog_metadata", asset=target, reason="owner field")]
    reads += [call("get_lineage", asset=target, direction="both", max_hops=i % 3) for i in range(24)]

    def good(messages):
        catalog = evidence_ids(messages, "catalog_metadata")[0]
        return plan([], questions=[f"No repository evidence names an owner for {target} ({catalog})."])

    script = reads + [format_final("{\"schema\": \"final-plan/2\"}"), final(good)]
    model = ScriptedLM(script)

    result_plan, receipts = run_steward_arm(workspace, "selective", model, 1800, logs_dir=tmp_path / "logs")

    assert receipts["status"] == "completed", receipts["error"]
    assert receipts["tool_rounds"] == 25
    assert receipts["repair_used"] is True
    assert receipts["limits"]["max_turns"] is None
    assert receipts["limits"]["agent_timeout_sec"] == 1800
    assert result_plan == json.loads((tmp_path / "logs/plan.json").read_text())
    assert receipts["retrieval"]["fetched"]["duplicates_suppressed"] > 0


def test_harbor_wrapper_hook() -> None:
    harbor = pytest.importorskip("catalog_steward.harbor", reason="B5 Harbor package not merged yet")
    assert harbor is not None
