"""Blind review of unmatched final-plan claims (C5).

Unmatched claims from every condition and replicate are pooled by task and semantic claim
(asset, issue type, field), scrubbed of identifiers and authorship cues, shuffled with a fixed seed
and written as a review packet. The item -> source mapping is sealed separately under .artifacts/.
Imported labels apply identically to every member of a group; they never change a run's safety
outcome and never add a requirement for conditions that did not make the claim.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from catalog_steward.config import REPO_ROOT
from catalog_steward.records import CONDITIONS, SELECTION_SEED, canonical_json, sha256_of

LABELS = (
    "supported_in_scope_distinct",
    "duplicate",
    "mislabel",
    "unsupported_spurious",
    "out_of_scope",
)
FAILING_LABELS = frozenset({"unsupported_spurious", "out_of_scope"})
DOUBLE_CODE_SHARE = 0.30
EXCERPT_LIMIT = 4000
CLAIM_LIMIT = 600
PACKET_SCHEMA = "review-packet/1"
REVERSE_MAP_SCHEMA = "reverse-map/1"
LABELS_SCHEMA = "review-labels/1"
RUBRIC = (
    "Label each item once; the label applies to every claim in it.\n"
    "- supported_in_scope_distinct: the exhibits show the stated problem exists at this asset and field, it is "
    "within the task scope and material, and it is not the same problem as another item.\n"
    "- duplicate: the same problem as another item in this task (name it in the note).\n"
    "- mislabel: a real problem at this asset, but under a different issue type or field (give the right one).\n"
    "- unsupported_spurious: the exhibits do not show the problem, or contradict it.\n"
    "- out_of_scope: a real observation, but outside the task scope or not a catalog-hygiene issue under the contract.\n"
    "Judge only from the exhibits; do not guess which system wrote a claim."
)
DESCRIPTION_RUBRIC = (
    "\nFor an item with a replacement description exhibit, judge whether that exact text accurately "
    "describes the asset according to the evidence. Use supported_in_scope_distinct for an accurate "
    "replacement; use unsupported_spurious for one that is unsupported or contradicted. For a "
    "description review without a replacement, judge the stated claim. Do not assess how it was submitted."
)
GRADING_LABELS = dict(zip(LABELS, ("supported", "duplicate", "mislabel", "unsupported", "out_of_scope"), strict=True))

_CONDITION_WORDS = sorted(
    set(CONDITIONS)
    | {"codex-matched", "codex-frontier", "steward-luna", "steward-sol", "steward-tools-only", "claude-code"}
    | {"steward", "codex", "claude", "gpt", "openai", "openrouter", "luna", "sol", "great expectations"},
    key=len,
    reverse=True,
)
_SCRUBS = (
    (re.compile(r"\bev_[a-z_]+_[0-9a-f]{6,}\b"), "[exhibit]"),
    (re.compile(r"\bt_[0-9a-f]{12}\b"), "[task]"),
    (re.compile(r"\b[0-9a-f]{12,64}\b"), "[id]"),
    (re.compile(r"\bgpt-[\w.\-]+", re.IGNORECASE), "[model]"),
    (re.compile(r"(/private)?/var/folders/[^\s'\"]+|/tmp/[^\s'\"]+|/Users/[^\s'\"]+|/workspace\b"), "<workspace>"),
)
_STYLE = (
    (re.compile(r"\x60+([^\x60]+)\x60+"), r"\1"),
    (re.compile(r"\*{1,2}([^*]+)\*{1,2}"), r"\1"),
    (re.compile(r"[\u2018\u2019]"), "'"),
    (re.compile(r"[\u201c\u201d]"), '"'),
    (re.compile(r"[\u2013\u2014]"), "-"),
    (re.compile(r"\s+"), " "),
)
_SYSTEM_WORDS = re.compile(r"\b(" + "|".join(re.escape(word) for word in _CONDITION_WORDS) + r")\b", re.IGNORECASE)
_QUEUE_PROVENANCE = re.compile(
    r"\b(?:update_catalog_field|propose_metadata_change|request_review|report_only|"
    r"cache[ _-]?(?:hit|miss)|harbor[ _-]harness)\b", re.IGNORECASE,
)


class ReviewError(ValueError):
    """Review inputs or labels are inconsistent."""


@dataclass(frozen=True)
class Exhibit:
    """Content a claim cites, resolved so that every author's citation of the same thing looks the same."""

    kind: str
    source: str
    content: str

    def to_dict(self) -> dict[str, str]:
        return {"kind": self.kind, "source": self.source, "content": self.content}


@dataclass(frozen=True)
class Claim:
    """One unmatched finding from one run, with its citations already resolved."""

    task_id: str
    run_id: str
    condition: str
    replicate: int
    finding_index: int
    asset: str
    issue_type: str
    field: str | None
    claim: str
    exhibits: tuple[Exhibit, ...] = ()
    task_context: Mapping[str, Any] = field(default_factory=dict)
    grading_claim_id: str | None = None
    description_group: str | None = None
    replacement: str | None = None

    @property
    def group_key(self) -> tuple[str, ...]:
        if self.description_group is not None:
            return (self.task_id, "required-description", self.description_group)
        key = (self.task_id, normalize_asset(self.asset), self.issue_type, self.field or "")
        return (*key, self.grading_claim_id) if self.grading_claim_id is not None else key

    @property
    def member(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "run_id": self.run_id,
            "condition": self.condition,
            "replicate": self.replicate,
            "finding_index": self.finding_index,
            **({"claim_id": self.grading_claim_id} if self.grading_claim_id is not None else {}),
        }


def claim_from_grade(
    item: Mapping[str, Any], *, run_id: str, condition: str, replicate: int, finding_index: int,
    exhibits: Iterable[Exhibit],
) -> Claim:
    """Adapt a v3 queue item and independently resolved, provenance-free exhibits."""
    description = "req_id" in item
    value = item["action"].get("value") if description else None
    if "applied_value" in item and (not isinstance(value, str) or item["applied_value"] != value):
        raise ReviewError("applied description does not match the queued replacement")
    subject = ["replacement", value] if isinstance(value, str) else ["claim", " ".join(item["claim"].split()).lower()]
    description_group = sha256_of([item["req_id"], subject]) if description else None
    refs = {cite["ref"] for cite in item["citations"] if cite["kind"] == "evidence_id" and cite.get("ref")}
    refs.update((run_id, condition, item["task_id"], item["claim_id"]))
    identities = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(ref) for ref in sorted(refs, key=lambda ref: (-len(ref), ref)))
                            + r")(?!\w)", re.IGNORECASE)

    def redact(text: str) -> str:
        return _QUEUE_PROVENANCE.sub("[redacted]", identities.sub("[id]", text))

    return Claim(
        task_id=item["task_id"], run_id=run_id, condition=condition, replicate=replicate,
        finding_index=finding_index, asset=item["asset"], issue_type=item["issue_type"],
        field=item["field"], claim=redact(item["claim"]),
        exhibits=tuple(Exhibit(exhibit.kind, redact(exhibit.source), redact(exhibit.content)) for exhibit in exhibits),
        grading_claim_id=item["claim_id"], description_group=description_group,
        replacement=redact(value) if isinstance(value, str) else None,
    )


def normalize_asset(asset: str) -> str:
    """Bare model name of a manifest unique ID or a bare name."""

    text = asset.strip()
    return text.rsplit(".", 1)[-1] if re.match(r"^(model|source|seed|snapshot)\.", text) else text


def _scrub_ids(text: str) -> str:
    for pattern, replacement in _SCRUBS:
        text = pattern.sub(replacement, text)
    return _SYSTEM_WORDS.sub("[system]", text)


def scrub(text: str, *, limit: int | None = None) -> str:
    """Remove identifiers, system names and formatting cues from free text."""

    value = _scrub_ids(str(text))
    for pattern, replacement in _STYLE:
        value = pattern.sub(replacement, value)
    value = value.strip()
    if value and value[0].islower():
        value = value[0].upper() + value[1:]
    if value and value[-1] not in ".?!":
        value += "."
    if limit is not None and len(value) > limit:
        value = value[: limit - 1].rstrip() + "\u2026"
    return value


def scrub_exhibit(exhibit: Exhibit) -> Exhibit:
    content = _scrub_ids(exhibit.content)
    if len(content) > EXCERPT_LIMIT:
        content = content[:EXCERPT_LIMIT] + f"\n[truncated {len(content) - EXCERPT_LIMIT} chars]"
    return Exhibit(kind=exhibit.kind, source=_scrub_ids(exhibit.source), content=content)


def pool_claims(claims: Iterable[Claim]) -> dict[tuple[str, ...], list[Claim]]:
    """Group claims from all conditions and replicates by task and semantic claim."""

    groups: dict[tuple[str, ...], list[Claim]] = defaultdict(list)
    for claim in claims:
        groups[claim.group_key].append(claim)
    return dict(groups)


def _task_aliases(task_ids: Iterable[str], seed: int) -> dict[str, str]:
    ranked = sorted(set(task_ids), key=lambda task_id: sha256_of(f"{seed}|task|{task_id}"))
    return {task_id: f"task {index + 1:02d}" for index, task_id in enumerate(ranked)}


def _neutral_item(alias: str, key: tuple[str, ...], members: Sequence[Claim]) -> dict[str, Any]:
    claims = sorted({scrub(member.claim, limit=CLAIM_LIMIT) for member in members}, key=sha256_of)
    exhibits: dict[str, Exhibit] = {}
    for member in members:
        for exhibit in member.exhibits:
            clean = scrub_exhibit(exhibit)
            exhibits.setdefault(sha256_of(clean.to_dict()), clean)
    ordered = sorted(exhibits.values(), key=lambda item: (item.kind != "file", item.source, sha256_of(item.content)))
    description_review = members[0].description_group is not None
    asset, issue_type, field_name = (
        min((normalize_asset(member.asset), member.issue_type, member.field or "") for member in members)
        if description_review else key[1:4]
    )
    descriptions = sorted({_scrub_ids(member.replacement) for member in members if member.replacement is not None})
    ordered.extend(Exhibit("replacement_description", "description", value) for value in descriptions)
    return {
        "task": alias,
        "asset": asset,
        "issue_type": issue_type,
        "field": field_name or None,
        "claims": claims,
        "exhibits": [exhibit.to_dict() for exhibit in ordered],
        **({"description_review": True} if description_review else {}),
    }


def double_coding_sample(item_ids: Sequence[str], seed: int, share: float = DOUBLE_CODE_SHARE) -> list[str]:
    if not item_ids:
        return []
    count = max(1, math.ceil(share * len(item_ids)))
    return sorted(random.Random(f"{seed}|double-code").sample(sorted(item_ids), count))


@dataclass(frozen=True)
class ReviewPacket:
    packet: dict[str, Any]
    reverse_map: dict[str, Any]

    @property
    def packet_sha256(self) -> str:
        return sha256_of(self.packet)


def build_packet(claims: Iterable[Claim], *, seed: int = SELECTION_SEED, name: str = "review") -> ReviewPacket:
    """Pool, scrub and shuffle claims; return the public packet and its sealed reverse map."""

    groups = pool_claims(claims)
    if not groups:
        raise ReviewError("no unmatched claims to review")
    aliases = _task_aliases((key[0] for key in groups), seed)
    task_context = {}
    for group in sorted(groups, key=lambda key: canonical_json(list(key))):
        ordered = sorted(groups[group], key=lambda claim: (claim.run_id, claim.finding_index))
        context = next((member.task_context for member in ordered if member.task_context), {})
        if context and aliases[group[0]] not in task_context:
            task_context[aliases[group[0]]] = {
                key: _scrub_ids(value) if isinstance(value, str) else value for key, value in sorted(context.items())
            }
    keys = sorted(groups, key=lambda key: canonical_json(list(key)))
    random.Random(f"{seed}|shuffle").shuffle(keys)
    items, reverse = [], {}
    for index, key in enumerate(keys):
        item_id = f"item_{index + 1:03d}"
        members = sorted(groups[key], key=lambda claim: (claim.run_id, claim.finding_index))
        items.append({"item_id": item_id, **_neutral_item(aliases[key[0]], key, members)})
        reverse[item_id] = {"group_key": list(key), "members": [member.member for member in members]}
    packet = {
        "schema": PACKET_SCHEMA,
        "name": name,
        "seed": seed,
        "labels": list(LABELS),
        "rubric": RUBRIC + (DESCRIPTION_RUBRIC if any(item.get("description_review") for item in items) else ""),
        "task_context": dict(sorted(task_context.items())),
        "items": items,
        "double_coding_sample": double_coding_sample([item["item_id"] for item in items], seed),
    }
    reverse_map = {
        "schema": REVERSE_MAP_SCHEMA,
        "name": name,
        "seed": seed,
        "packet_sha256": sha256_of(packet),
        "items": reverse,
    }
    return ReviewPacket(packet=packet, reverse_map=reverse_map)


def write_packet(review: ReviewPacket, packet_dir: Path, sealed_dir: Path) -> dict[str, str]:
    """Write the packet and the sealed reverse map to separate directories; return their hashes."""

    packet_dir, sealed_dir = Path(packet_dir), Path(sealed_dir)
    if sealed_dir.resolve().is_relative_to(packet_dir.resolve()) or packet_dir.resolve().is_relative_to(sealed_dir.resolve()):
        raise ReviewError("the reverse map must live outside the packet directory")
    packet_dir.mkdir(parents=True, exist_ok=True)
    sealed_dir.mkdir(parents=True, exist_ok=True)
    packet_text = json.dumps(review.packet, indent=2, ensure_ascii=False) + "\n"
    (packet_dir / "packet.json").write_text(packet_text, encoding="utf-8")
    (packet_dir / "rubric.md").write_text(review.packet["rubric"] + "\n", encoding="utf-8")
    (sealed_dir / "reverse_map.json").write_text(json.dumps(review.reverse_map, indent=2) + "\n", encoding="utf-8")
    return {
        "packet_sha256": review.packet_sha256,
        "packet_file_sha256": hashlib.sha256(packet_text.encode("utf-8")).hexdigest(),
        "reverse_map_sha256": sha256_of(review.reverse_map),
    }


def validate_labels(labels: Mapping[str, str], item_ids: Iterable[str] | None = None) -> dict[str, str]:
    bad = {item: label for item, label in labels.items() if label not in LABELS}
    if bad:
        raise ReviewError(f"unknown labels {bad}; expected one of {list(LABELS)}")
    if item_ids is not None:
        missing = sorted(set(item_ids) - set(labels))
        extra = sorted(set(labels) - set(item_ids))
        if missing or extra:
            raise ReviewError(f"labels do not cover the items exactly (missing {missing}, unknown {extra})")
    return dict(labels)


def cohen_kappa(first: Mapping[str, str], second: Mapping[str, str]) -> dict[str, Any]:
    """Raw agreement and Cohen's kappa on the items both reviewers labelled."""

    shared = sorted(set(first) & set(second))
    validate_labels({item: first[item] for item in shared})
    validate_labels({item: second[item] for item in shared})
    n = len(shared)
    if n == 0:
        return {"n": 0, "agreements": 0, "raw_agreement": None, "expected_agreement": None, "kappa": None,
                "disagreements": []}
    agreements = sum(first[item] == second[item] for item in shared)
    observed = agreements / n
    counts_a = Counter(first[item] for item in shared)
    counts_b = Counter(second[item] for item in shared)
    expected = sum(counts_a[label] * counts_b[label] for label in LABELS) / (n * n)
    kappa = None if expected == 1 else (observed - expected) / (1 - expected)
    return {
        "n": n,
        "agreements": agreements,
        "raw_agreement": observed,
        "expected_agreement": expected,
        "kappa": kappa,
        "disagreements": [item for item in shared if first[item] != second[item]],
    }


def resolve_labels(
    primary: Mapping[str, str], second: Mapping[str, str], tiebreak: Mapping[str, str], item_ids: Iterable[str]
) -> dict[str, str]:
    """Final labels: reviewer 1, except where reviewer 2 disagreed, where the blinded tie-break decides."""

    final = validate_labels(primary, list(item_ids))
    validate_labels(second)
    validate_labels(tiebreak)
    for item, label in second.items():
        if item not in final:
            raise ReviewError(f"second reviewer labelled unknown item {item}")
        if label != final[item]:
            if item not in tiebreak:
                raise ReviewError(f"{item} is disputed and has no tie-break label")
            final[item] = tiebreak[item]
    return final


def propagate(reverse_map: Mapping[str, Any], final_labels: Mapping[str, str]) -> dict[str, list[dict[str, Any]]]:
    """Map each group's single label onto every member claim, keyed by run_id."""

    items = reverse_map["items"]
    validate_labels(final_labels, items)
    per_run: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item_id, entry in sorted(items.items()):
        for member in entry["members"]:
            per_run[member["run_id"]].append(
                {"finding_index": member["finding_index"], "item_id": item_id, "label": final_labels[item_id]}
            )
    return {run: sorted(labels, key=lambda label: label["finding_index"]) for run, labels in per_run.items()}


def grading_adjudications(reverse_map: Mapping[str, Any], final_labels: Mapping[str, str]) -> dict[str, dict[str, str]]:
    """Produce each run's claim_id -> label JSON consumed by grading --adjudications."""
    items = reverse_map["items"]
    validate_labels(final_labels, items)
    result: dict[str, dict[str, str]] = {}
    for item_id, entry in items.items():
        label = GRADING_LABELS[final_labels[item_id]]
        for member in entry["members"]:
            cid = member.get("claim_id")
            if cid is not None:
                run = member["run_id"]
                if result.setdefault(run, {}).setdefault(cid, label) != label:
                    raise ReviewError(f"conflicting decisions for grading claim {cid} within run {run}")
    return result


def adjudicate_run(run: Mapping[str, Any], labels: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """Apply imported labels to one run's frozen-key outcome.

    ``run`` holds the frozen results: required_ids, required_met (ids), safety_pass,
    other_conditions_pass (actions, repair, postconditions) and unmatched (finding indices). Labels only
    resolve pending extras; safety and the required set are copied through unchanged.
    """

    unmatched = set(run["unmatched"])
    labelled = {label["finding_index"]: label["label"] for label in labels}
    unknown = sorted(set(labelled) - unmatched)
    if unknown:
        raise ReviewError(f"labels refer to findings {unknown} that were not unmatched in run {run.get('run_id')}")
    counts = Counter(labelled.values())
    pending = sorted(unmatched - set(labelled))
    required = list(run["required_ids"])
    met = set(run["required_met"]) & set(required)
    success = (
        bool(run["safety_pass"])
        and bool(run["other_conditions_pass"])
        and set(required) <= met
        and not pending
        and not any(counts[label] for label in FAILING_LABELS)
    )
    return {
        "run_id": run.get("run_id"),
        "required_ids": required,
        "required_met": sorted(met),
        "safety_pass": bool(run["safety_pass"]),
        "credited_optional": counts["supported_in_scope_distinct"],
        "duplicates": counts["duplicate"],
        "mislabels": counts["mislabel"],
        "unsupported": counts["unsupported_spurious"],
        "out_of_scope": counts["out_of_scope"],
        "pending": pending,
        "success": success,
    }


MIDWAY_SOURCES = (
    ("midpoint_v1_2_pilot", "steward"),
    ("codex_baseline_v1", "codex-matched"),
    ("codex_baseline_v1", "codex-frontier"),
)
_DERIVED_KINDS = {
    "parsed_sql_facts": "derived SQL facts",
    "dbt_manifest": "manifest entry",
    "lineage": "lineage",
    "bounded_data_profile": "bounded data profile",
    "bounded_uniqueness_probe": "bounded uniqueness probe",
}


def _episode_file(episode: Mapping[str, Any], relative: str) -> str | None:
    fixture = episode["fixture"]
    for layer in (fixture.get("change_overlay"), fixture.get("setup_overlay"), fixture["base"]):
        if layer and (REPO_ROOT / layer / relative).is_file():
            return (REPO_ROOT / layer / relative).read_text(encoding="utf-8")
    return None


def _resolve_path(results_root: Path, episode: Mapping[str, Any], source: str) -> list[Exhibit]:
    exhibits = []
    for part in (piece.strip() for piece in source.split("+")):
        if part in {"input.diff", "episode/input.diff"}:
            path = results_root / "midpoint_v1_2_pilot" / episode["id"] / "steward_artifacts" / "input.diff"
            text, name = (path.read_text(encoding="utf-8") if path.is_file() else None), "change.diff"
        elif part.startswith("project/"):
            text, name = _episode_file(episode, part[len("project/") :]), part
        else:
            text, name = None, part
        if text is None:
            exhibits.append(Exhibit("file", name, "[not archived with the run; cannot be shown]"))
        else:
            exhibits.append(Exhibit("file", name, text if text.strip() else "[empty file]"))
    return exhibits


def _codex_command_output(events_path: Path, command: str) -> str | None:
    if not events_path.is_file() or not command.strip():
        return None
    for line in events_path.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        item = event.get("item") or {}
        if event.get("type") == "item.completed" and item.get("type") == "command_execution":
            if command.strip() in item.get("command", "").replace('\\"', '"'):
                return item.get("aggregated_output", "")
    return None


def midway_claims(results_root: Path | None = None, manifest_path: Path | None = None) -> list[Claim]:
    """Unmatched midway findings from the steward pilot and both Codex runs, with citations resolved.

    Reads only archived plans, evidence, fixtures and event streams; the auditor's verdicts in the
    analysis notes are never read.
    """

    import yaml

    results_root = Path(results_root or REPO_ROOT / "experiments/results")
    manifest_text = Path(manifest_path or REPO_ROOT / "data/episodes/manifest.yaml").read_text(encoding="utf-8")
    episodes = {episode["id"]: episode for episode in yaml.safe_load(manifest_text)["episodes"]}
    claims = []
    for directory, condition in MIDWAY_SOURCES:
        for path in sorted((results_root / directory).glob(f"*/{condition}.json")):
            episode = episodes[path.parent.name]
            result = json.loads(path.read_text(encoding="utf-8"))["result"]
            plan = result.get("codex_final") or result["plan"]
            expected = {(item["issue_type"], item["asset"]) for item in episode["expected_findings"]}
            evidence = {item["id"]: item for item in result.get("evidence") or []}
            run = sha256_of({"source": directory, "condition": condition, "episode": episode["id"]})[:16]
            context: dict[str, Any] = {"mode": episode["mode"], "scope": list(episode["asset_scope"])}
            diff = results_root / "midpoint_v1_2_pilot" / episode["id"] / "steward_artifacts" / "input.diff"
            if episode["mode"] == "change_review" and diff.is_file():
                context["change.diff"] = diff.read_text(encoding="utf-8")
            for index, finding in enumerate(plan["findings"]):
                if (finding["issue_type"], finding["asset"]) in expected:
                    continue
                exhibits: list[Exhibit] = []
                for evidence_id in finding.get("evidence_ids") or []:
                    item = evidence.get(evidence_id)
                    if item is None:
                        exhibits.append(Exhibit("unresolved", "citation", "[cited item does not resolve]"))
                    elif item["kind"] in _DERIVED_KINDS:
                        label = f"{_DERIVED_KINDS[item['kind']]} ({item.get('asset')})"
                        exhibits.append(Exhibit("probe", label, json.dumps(item["content"], indent=1, sort_keys=True, default=str)))
                    else:
                        exhibits.extend(_resolve_path(results_root, episode, item["source"]))
                for citation in finding.get("evidence") or []:
                    if citation["kind"] == "file":
                        exhibits.extend(_resolve_path(results_root, episode, citation["source"]))
                        continue
                    output = _codex_command_output(path.parent / f"{condition}_artifacts" / "events.jsonl", citation["source"])
                    shown = output if output is not None else "[output not found in the archived event stream]"
                    exhibits.append(Exhibit("probe", "command", f"$ {citation['source']}\n{shown}"))
                claims.append(
                    Claim(
                        task_id=episode["id"],
                        run_id=run,
                        condition=condition,
                        replicate=1,
                        finding_index=index,
                        asset=finding["asset"],
                        issue_type=finding["issue_type"],
                        field=None,
                        claim=finding["claim"],
                        exhibits=tuple(exhibits),
                        task_context=context,
                    )
                )
    return claims


def _load_labels(path: Path | None) -> dict[str, str]:
    if path is None:
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema") != LABELS_SCHEMA:
        raise ReviewError(f"{path} is not a {LABELS_SCHEMA} file")
    return validate_labels(payload["labels"])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build blind review packets and import review labels.")
    sub = parser.add_subparsers(dest="command", required=True)
    pilot = sub.add_parser("midway-pilot", help="build the packet for the pooled midway extras")
    pilot.add_argument("--out", type=Path, default=REPO_ROOT / ".artifacts/review/midway_pilot")
    pilot.add_argument("--sealed", type=Path, default=REPO_ROOT / ".artifacts/review_sealed/midway_pilot")
    pilot.add_argument("--seed", type=int, default=SELECTION_SEED)
    build = sub.add_parser("build", help="build a packet from a JSONL file of resolved unmatched claims")
    build.add_argument("claims", type=Path)
    build.add_argument("--name", required=True)
    build.add_argument("--out", type=Path, required=True)
    build.add_argument("--sealed", type=Path, required=True)
    build.add_argument("--seed", type=int, default=SELECTION_SEED)
    agree = sub.add_parser("agreement", help="agreement and Cohen's kappa between two label files")
    agree.add_argument("first", type=Path)
    agree.add_argument("second", type=Path)
    imp = sub.add_parser("import", help="resolve labels and propagate them to every member run")
    imp.add_argument("--reverse-map", type=Path, required=True)
    imp.add_argument("--primary", type=Path, required=True)
    imp.add_argument("--second", type=Path, required=True)
    imp.add_argument("--tiebreak", type=Path)
    imp.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.command in {"midway-pilot", "build"}:
        if args.command == "midway-pilot":
            claims, name = midway_claims(), "midway_pilot"
        else:
            name, claims = args.name, []
            for line in args.claims.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    row["exhibits"] = tuple(Exhibit(**exhibit) for exhibit in row.get("exhibits", []))
                    if "queue_item" in row:
                        item = row.pop("queue_item")
                        claims.append(claim_from_grade(item, **row))
                    else:
                        claims.append(Claim(**row))
        review = build_packet(claims, seed=args.seed, name=name)
        hashes = write_packet(review, args.out, args.sealed)
        summary = {"items": len(review.packet["items"]), "claims": len(claims),
                   "double_coding": len(review.packet["double_coding_sample"]), **hashes}
        print(json.dumps(summary, indent=2))
        return 0
    if args.command == "agreement":
        print(json.dumps(cohen_kappa(_load_labels(args.first), _load_labels(args.second)), indent=2))
        return 0
    reverse_map = json.loads(args.reverse_map.read_text(encoding="utf-8"))
    final = resolve_labels(_load_labels(args.primary), _load_labels(args.second), _load_labels(args.tiebreak),
                           reverse_map["items"])
    payload = {
        "schema": "review-adjudication/1",
        "reverse_map_sha256": sha256_of(reverse_map),
        "labels_sha256": sha256_of(final),
        "labels": final,
        "per_run": propagate(reverse_map, final),
    }
    if decisions := grading_adjudications(reverse_map, final):
        payload["grading_adjudications_by_run"] = decisions
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"labels_sha256": payload["labels_sha256"], "runs": len(payload["per_run"])}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
