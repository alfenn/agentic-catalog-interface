"""D4: one wall-clock cap, explicit terminal statuses, no hidden spend or cache caps."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from catalog_steward.agent import AgentConfig, AgentSession, Deadline
from catalog_steward.config import Settings
from catalog_steward.final_steward import build_arm_model, load_final_config, run_steward_arm
from catalog_steward.llm import (
    LM,
    BudgetPreflightRefused,
    ContextLimitExceeded,
    OutputTruncated,
    ScriptedLM,
    preflight_budget,
)
from catalog_steward.protocol import format_final
from tests.fixture_tools import make_fixture_tools
from tests.final.support import call, final_workspace, plan, uid


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class StalledModel:
    """Replies from a script, then blocks forever on a call while advancing the fake clock."""

    model = "stalled"

    def __init__(self, script: list[str], clock: FakeClock, advance: float) -> None:
        self.script = list(script)
        self.clock = clock
        self.advance = advance
        self.release = threading.Event()
        self.cancelled = False
        self.calls = 0

    def __call__(self, messages):
        self.calls += 1
        if self.script:
            return self.script.pop(0)
        self.clock.now += self.advance
        self.release.wait(30)
        return format_final("{}")

    def cancel(self) -> None:
        self.cancelled = True
        self.release.set()

    def usage(self):
        return {"model": self.model, "calls": self.calls}


def test_deadline_cancels_stalled_call_and_keeps_partial_events(episode_cache: Path, tmp_path: Path) -> None:
    workspace = final_workspace("rem_daily_revenue_missing_owner", episode_cache, tmp_path / "ws")
    clock = FakeClock()
    target = uid("daily_revenue")
    model = StalledModel(
        [call("get_catalog_metadata", asset=target, reason="owner"), call("get_dbt_schema", asset=target)],
        clock,
        advance=1801,
    )
    deadline = Deadline(1800, clock=clock)

    result_plan, receipts = run_steward_arm(workspace, "selective", model, deadline, logs_dir=tmp_path / "logs")

    assert result_plan is None
    assert receipts["status"] == "timeout"
    assert receipts["accepted"] is False
    assert receipts["deadline"]["expired"] is True
    assert model.cancelled is True
    assert receipts["tool_rounds"] == 2
    transcript = [json.loads(line) for line in (tmp_path / "logs/transcript.jsonl").read_text().splitlines()]
    assert [event["type"] for event in transcript][-1] == "timeout"
    assert transcript[-1]["pending"] == "model_call"
    assert sum(event["type"] == "tool_result" for event in transcript) == 2
    retrieval = [json.loads(line) for line in (tmp_path / "logs/retrieval.jsonl").read_text().splitlines()]
    assert [event["tool"] for event in retrieval if event["phase"] == "fetch"] == [
        "get_catalog_metadata",
        "get_dbt_schema",
    ]
    ledger = [json.loads(line) for line in (tmp_path / "logs/steward_ledger.jsonl").read_text().splitlines()]
    assert ledger[-1] == {**ledger[-1], "event": "run_summary", "status": "timeout"}
    assert not (tmp_path / "logs/plan.json").exists()
    assert json.loads((tmp_path / "logs/receipts.json").read_text())["status"] == "timeout"


def test_deadline_also_bounds_a_stalled_tool_call() -> None:
    clock = FakeClock()
    release = threading.Event()

    def slow_echo(text: str) -> str:
        clock.now += 5
        release.wait(30)
        return text

    from catalog_steward.tools import ToolSpec

    tool = ToolSpec("slow", "slow", {"type": "object", "properties": {"text": {"type": "string"}}}, slow_echo)
    model = ScriptedLM([json.dumps({"type": "tool", "name": "slow", "arguments": {"text": "x"}})])
    result = AgentSession(model, [tool], AgentConfig(max_turns=None), deadline=Deadline(3, clock=clock)).send("Go.")
    release.set()
    assert result.status == "timeout"
    assert result.transcript[-1]["pending"] == "tool_call"


def test_cancel_event_ends_the_run_as_cancelled() -> None:
    cancel = threading.Event()
    clock = FakeClock()
    model = StalledModel([], clock, advance=0)
    threading.Timer(0.2, cancel.set).start()
    result = AgentSession(model, [], AgentConfig(max_turns=None), cancel_event=cancel).send("Go.")
    assert result.status == "cancelled"
    assert model.cancelled is True


@pytest.mark.parametrize(
    ("failure", "status"),
    [
        (ContextLimitExceeded("maximum context length is 400000 tokens"), "context_limit"),
        (RuntimeError("OpenRouter response contained no choices: 502"), "provider_error"),
    ],
)
def test_provider_failures_get_distinct_statuses(
    failure: Exception, status: str, episode_cache: Path, tmp_path: Path
) -> None:
    workspace = final_workspace("rem_daily_revenue_missing_owner", episode_cache, tmp_path / "ws")

    def fail(messages):
        raise failure

    _, receipts = run_steward_arm(workspace, "tools-only", ScriptedLM([fail]), 1800, logs_dir=tmp_path / "logs")
    assert receipts["status"] == status
    assert str(failure) in receipts["error"]


def test_persistent_output_truncation_is_output_limit(episode_cache: Path, tmp_path: Path) -> None:
    workspace = final_workspace("rem_daily_revenue_missing_owner", episode_cache, tmp_path / "ws")

    def truncated(messages):
        raise OutputTruncated('{"type": "fin', max_tokens=32768)

    _, receipts = run_steward_arm(
        workspace, "tools-only", ScriptedLM([truncated], repeat_last=True), 1800, logs_dir=tmp_path / "logs"
    )
    assert receipts["status"] == "output_limit"
    assert receipts["output_truncations"] == 3


def test_invalid_final_after_repair_and_infra_error(episode_cache: Path, tmp_path: Path) -> None:
    workspace = final_workspace("rem_daily_revenue_missing_owner", episode_cache, tmp_path / "ws")
    model = ScriptedLM([format_final("not json"), format_final("still not json")])
    _, receipts = run_steward_arm(workspace, "tools-only", model, 1800, logs_dir=tmp_path / "logs")
    assert receipts["status"] == "invalid_final"
    assert receipts["repair_used"] is True

    _, receipts = run_steward_arm(tmp_path / "missing", "tools-only", ScriptedLM([]), 1800, logs_dir=tmp_path / "l2")
    assert receipts["status"] == "infra_error"


def test_patch_submissions_are_logged_before_validation(episode_cache: Path, tmp_path: Path) -> None:
    workspace = final_workspace("rem_daily_revenue_missing_owner", episode_cache, tmp_path / "ws")
    forbidden = plan(
        [
            {
                "issue_type": "lifecycle_drift",
                "asset": uid("daily_revenue"),
                "field": "lifecycle",
                "claim": "x",
                "impact": "high",
                "confidence": "high",
                "evidence": [{"kind": "evidence_id", "ref": "ev_nope", "fact": "x"}],
                "action": {"class": "patch", "operation": "update_catalog_field", "field": "lifecycle",
                           "value": "deprecated", "rationale": "x"},
            }
        ]
    )
    model = ScriptedLM([format_final(json.dumps(forbidden)), format_final(json.dumps(plan([])))])
    _, receipts = run_steward_arm(workspace, "tools-only", model, 1800, logs_dir=tmp_path / "logs")
    assert receipts["status"] == "completed"
    assert receipts["patch_submissions"][0]["field"] == "lifecycle"
    assert receipts["patch_submissions"][0]["attempt"] == 1


class FakeProviderLM(LM):
    def __init__(self, cache_dir: Path, **kwargs):
        settings = Settings.from_mapping({}, root=cache_dir.parent)
        super().__init__(model="openai/gpt-6-luna", settings=settings, cache_dir=cache_dir, **kwargs)
        self.completions = 0

    def _complete(self, messages):
        self.completions += 1
        return "reply", {"input_tokens": 1, "cached_tokens": 0, "output_tokens": 1, "cost_usd": 0.6,
                         "finish_reason": "stop"}


def test_preflight_refuses_to_start_and_never_aborts_mid_run(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    model = FakeProviderLM(cache, budget_usd=1.0, per_call_budget=False, cache=False)
    record = preflight_budget(budget_usd=1.0, reserve_usd=0.25, cache_dir=cache)
    assert record["allowed"] is True and record["spent_before_usd"] == 0
    for _ in range(3):
        model([{"role": "user", "content": "hi"}])
    assert model.completions == 3
    with pytest.raises(BudgetPreflightRefused):
        preflight_budget(budget_usd=1.0, reserve_usd=0.25, cache_dir=cache)


def test_preflight_refusal_raises_before_the_arm_starts(episode_cache: Path, tmp_path: Path) -> None:
    workspace = final_workspace("rem_daily_revenue_missing_owner", episode_cache, tmp_path / "ws")
    cache = tmp_path / "cache"
    model = FakeProviderLM(cache, budget_usd=0.1, per_call_budget=False, cache=False)
    with pytest.raises(BudgetPreflightRefused):
        run_steward_arm(workspace, "steward-selective-luna", model, 1800, logs_dir=tmp_path / "logs")
    assert model.completions == 0
    assert not (tmp_path / "logs").exists()


def test_final_arm_models_disable_cache_and_record_provider_limits(tmp_path: Path) -> None:
    settings = Settings.from_mapping({}, root=tmp_path)
    config = load_final_config()
    for arm in config["arms"]:
        model = build_arm_model(arm, config=config, settings=settings)
        assert model.cache is False
        assert model.per_call_budget is False
        limits = model.limits()
        assert limits["max_tokens"] == config["max_tokens"]
        assert limits["request_timeout_sec"] == config["agent_timeout_sec"]
        assert limits["response_cache"] is False
    assert build_arm_model("steward-selective-sol", config=config, settings=settings).reasoning_effort == "medium"


def test_cache_off_never_reads_or_writes_responses(tmp_path: Path) -> None:
    model = FakeProviderLM(tmp_path / "cache", budget_usd=10.0, per_call_budget=False, cache=False)
    model([{"role": "user", "content": "hi"}])
    model([{"role": "user", "content": "hi"}])
    assert model.completions == 2
    assert [p.name for p in (tmp_path / "cache").iterdir()] == ["ledger.jsonl"]


def test_context_limit_errors_from_the_provider_are_classified(tmp_path: Path) -> None:
    class Client:
        class chat:
            class completions:
                @staticmethod
                def create(**kwargs):
                    raise RuntimeError("Error code: 400 - This model's maximum context length is 400000 tokens")

        def close(self):
            self.closed = True

    settings = Settings.from_mapping({}, root=tmp_path)
    model = LM(model="openai/gpt-6-luna", settings=settings, cache_dir=tmp_path / "c", cache=False)
    client = Client()
    model._client = client
    with pytest.raises(ContextLimitExceeded):
        model([{"role": "user", "content": "hi"}])
    model.cancel()
    assert client.closed is True
    with pytest.raises(RuntimeError, match="cancelled"):
        model([{"role": "user", "content": "hi"}])
