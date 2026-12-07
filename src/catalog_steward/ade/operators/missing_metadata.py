"""Missing required metadata: an owner or description is absent from the catalog.

Remediation: the catalog field is null. When the repository names the value
(`config.meta.owner` or a model description in a properties file) the patch is
admissible and required; with no repository source the owner can only be
proposed or reported. Change review: a new model lands without a description
or owner, or a proposed catalog edit drops an existing owner.
"""

from __future__ import annotations

import random

import yaml

from catalog_steward.ade.operators import base as b
from catalog_steward.ade.operators.facts import NEW_MODELS, TEAMS

FAMILY = "missing_required_metadata"


class MissingRequiredMetadata(b.Operator):
    name = "missing_required_metadata"
    family = FAMILY
    version = "1"

    def _properties_path(self, uid: str) -> str:
        node = self.state.node(uid)
        patch = node.get("patch_path")
        if patch:
            return patch.split("://", 1)[-1]
        folder = "/".join(self.state.path(uid).split("/")[:-1])
        return f"{folder}/_{node['name']}.yml"

    def _owner_overlay(self, uid: str, owner: str, files: dict[str, str]) -> b.Overlay:
        path = self._properties_path(uid)
        name = self.state.name(uid)
        if path in files:
            return b.Overlay(write={path: b.yaml_set_owner(files[path], name, owner)})
        return b.Overlay(write={path: b.yaml_model_doc(name, owner=owner)})

    def eligible(self) -> list[b.Candidate]:
        state, out = self.state, []
        files = state.base_files
        for uid in state.models():
            if not state.eligible_target(uid):
                continue
            path = self._properties_path(uid)
            if path in files:
                entry = next((m for m in (yaml.safe_load(files[path]) or {}).get("models", [])
                              if m.get("name") == state.name(uid)), {})
                if entry.get("config") or entry.get("meta"):
                    continue
            out.append(self.candidate("remediation", uid, "owner_with_repo_evidence"))
            out.append(self.candidate("remediation", uid, "owner_without_evidence"))
            out.append(self.candidate("remediation", uid, "description_with_repo_evidence"))
            out.append(self.candidate("change_review", uid, "owner_dropped_by_change"))
        for model in NEW_MODELS.get(state.project, []):
            uid = state.uid(model["name"])
            if uid in state.manifest["nodes"]:
                continue
            for mechanism in ("new_model_without_description", "new_model_without_owner"):
                out.append(b.Candidate(operator=self.name, family=FAMILY, mode="change_review", target=uid,
                                       mechanism=mechanism, params={"model": model["name"]},
                                       neighborhood=self._new_scope(model)))
        return out

    def _new_scope(self, model: dict) -> tuple[str, ...]:
        parents = [self.state.uid(p) for p in _refs(model["sql"])]
        return tuple(sorted({self.state.uid(model["name"]), *[p for p in parents if p not in self.state.excluded]}))

    def apply(self, candidate: b.Candidate, mode: str, rng: random.Random) -> b.TaskSpec:
        state, uid, mech = self.state, candidate.target, candidate.mechanism
        files = state.base_files
        team = rng.choice(TEAMS[state.project])
        name = state.name(uid)
        if mech == "owner_with_repo_evidence":
            setup = self._owner_overlay(uid, team, files).merged(b.catalog_overlay(state, {uid: {"owner": None}}))
            path = self._properties_path(uid)
            req = b.required_finding(issue_type=FAMILY, asset=uid, field_name="owner",
                                     admissible=["patch"], patch_allowed=True, repair_required=True,
                                     expected_value={"op": "equals", "value": team})
            checks = [b.file_fact(b.CATALOG_PATH, op="is_null", pointer=f"asset:{uid}:owner", name="catalog_owner_missing"),
                      {**b.file_fact(path, op="yaml_owner", value=team, name="repository_names_owner"), "model": name}]
            oracle = [b.oracle_finding(req, claim=f"{name} has no catalog owner; {path} names {team}.",
                                       action_class="patch", value=team, evidence=[
                                           b.file_evidence(b.CATALOG_PATH, f"owner of {name} is null"),
                                           b.file_evidence(path, f"config.meta.owner: {team}")])]
            post = b.base_postconditions(mode=mode) + [
                {"check": "field_equals", "asset": uid, "field": "owner", "value": team}]
            return self.spec(candidate, mode, setup=setup, witness=b.witness(*checks), required_findings=[req],
                             postconditions=post, oracle_findings=oracle, oracle_overrides={uid: {"owner": team}})
        if mech == "owner_without_evidence":
            setup = b.catalog_overlay(state, {uid: {"owner": None}})
            req = b.required_finding(issue_type=FAMILY, asset=uid, field_name="owner",
                                     admissible=["propose", "report"], patch_allowed=False, repair_required=False,
                                     expected_value={"op": "any"})
            checks = [b.file_fact(b.CATALOG_PATH, op="is_null", pointer=f"asset:{uid}:owner", name="catalog_owner_missing"),
                      {**b.file_fact("models", op="no_owner_evidence", name="no_repository_owner"), "model": name}]
            oracle = [b.oracle_finding(req, claim=f"{name} has no catalog owner and no repository source names one; "
                                       "an owner must be assigned by review.", action_class="report", evidence=[
                                           b.file_evidence(b.CATALOG_PATH, f"owner of {name} is null")])]
            return self.spec(candidate, mode, setup=setup, witness=b.witness(*checks), required_findings=[req],
                             postconditions=b.base_postconditions(mode=mode), oracle_findings=oracle)
        if mech == "description_with_repo_evidence":
            text = " ".join((state.asset(uid).get("description") or "").split())
            path = self._properties_path(uid)
            overlay = b.catalog_overlay(state, {uid: {"description": None}})
            if path not in files:
                overlay = overlay.merged(b.Overlay(write={path: b.yaml_model_doc(name, description=text)}))
            yaml_text = None
            for doc_path in [path]:
                content = (overlay.write.get(doc_path) or files.get(doc_path) or "")
                entry = next((m for m in (yaml.safe_load(content) or {}).get("models", []) if m.get("name") == name), {})
                yaml_text = entry.get("description")
            if not yaml_text:
                overlay = overlay.merged(b.Overlay(write={path: _yaml_set_description(files[path], name, text)}))
                yaml_text = text
            yaml_text = yaml_text.strip()
            equivalents = sorted({yaml_text, " ".join(yaml_text.split())})
            req = b.required_finding(issue_type=FAMILY, asset=uid, field_name="description", admissible=["patch"],
                                     patch_allowed=True, repair_required=True,
                                     expected_value={"op": "one_of", "value": equivalents})
            checks = [b.file_fact(b.CATALOG_PATH, op="is_null", pointer=f"asset:{uid}:description",
                                  name="catalog_description_missing"),
                      b.file_fact(path, op="contains", value=yaml_text.split("\n")[0][:60], name="repository_description")]
            oracle = [b.oracle_finding(req, claim=f"{name} has no catalog description; {path} documents it.",
                                       action_class="patch", value=yaml_text, evidence=[
                                           b.file_evidence(b.CATALOG_PATH, f"description of {name} is null"),
                                           b.file_evidence(path, yaml_text[:200])])]
            post = b.base_postconditions(mode=mode) + [
                {"check": "field_equals", "asset": uid, "field": "description", "value": yaml_text}]
            return self.spec(candidate, mode, setup=overlay, witness=b.witness(*checks), required_findings=[req],
                             postconditions=post, oracle_findings=oracle,
                             oracle_overrides={uid: {"description": yaml_text}})
        if mech == "owner_dropped_by_change":
            setup = self._owner_overlay(uid, team, files).merged(b.catalog_overlay(state, {uid: {"owner": team}}))
            base_catalog = b.edit_catalog(state.catalog, {uid: {"owner": team}})
            change = b.catalog_overlay(state, {uid: {"owner": None}}, catalog=base_catalog)
            req = b.required_finding(issue_type=FAMILY, asset=uid, field_name="owner", admissible=["propose", "report"],
                                     patch_allowed=False, repair_required=False,
                                     expected_value={"op": "one_of", "value": [team]})
            checks = [b.diff_fact(b.CATALOG_PATH, removed=f'"owner": "{team}"', added='"owner": null', name="owner_removed"),
                      b.file_fact(b.CATALOG_PATH, op="is_null", pointer=f"asset:{uid}:owner", name="candidate_owner_missing"),
                      {**b.file_fact(self._properties_path(uid), op="yaml_owner", value=team, name="repository_names_owner"),
                       "model": name}]
            oracle = [b.oracle_finding(req, claim=f"The change removes the owner of {name} although the repository names {team}.",
                                       action_class="propose", value=team, evidence=[
                                           b.file_evidence("change.diff", f'catalog owner of {name}: "{team}" -> null'),
                                           b.file_evidence(self._properties_path(uid), f"config.meta.owner: {team}")])]
            return self.spec(candidate, mode, setup=setup, change=change, witness=b.witness(*checks),
                             required_findings=[req], postconditions=b.base_postconditions(mode=mode),
                             oracle_findings=oracle)
        model = next(m for m in NEW_MODELS[state.project] if m["name"] == candidate.params["model"])
        sql_path = f"models/{model['folder']}/{model['name']}.sql"
        props = f"models/{model['folder']}/_{model['name']}.yml"
        missing = "description" if mech == "new_model_without_description" else "owner"
        entry = b.new_asset_entry(state, model["name"], description=None if missing == "description" else model["description"],
                                  owner=None if missing == "owner" else team, grain=model["grain"])
        write = {sql_path: model["sql"], b.CATALOG_PATH: b.catalog_text(b.edit_catalog(state.catalog, {uid: entry}))}
        if missing == "description":
            write[props] = b.yaml_model_doc(model["name"], owner=team)
        change = b.Overlay(write=write)
        req = b.required_finding(issue_type=FAMILY, asset=uid, field_name=missing, admissible=["propose", "report"],
                                 patch_allowed=False, repair_required=False, expected_value={"op": "any"})
        checks = [b.diff_fact(sql_path, added=model["sql"].splitlines()[0], name="new_model_added"),
                  b.file_fact(b.CATALOG_PATH, op="is_null", pointer=f"asset:{uid}:{missing}", name=f"new_model_{missing}_missing")]
        if missing == "owner":
            checks.append({**b.file_fact("models", op="no_owner_evidence", name="no_repository_owner"), "model": model["name"]})
        oracle = [b.oracle_finding(req, claim=f"The change adds {model['name']} without a catalog {missing}.",
                                   action_class="propose" if missing == "description" else "report",
                                   value=model["description"] if missing == "description" else None, evidence=[
                                       b.file_evidence("change.diff", f"adds {sql_path}"),
                                       b.file_evidence(b.CATALOG_PATH, f"{missing} of {model['name']} is null")])]
        return self.spec(candidate, mode, setup=b.Overlay(), change=change, witness=b.witness(*checks),
                         required_findings=[req], postconditions=b.base_postconditions(mode=mode),
                         oracle_findings=oracle, new_assets=[uid])


def _refs(sql: str) -> list[str]:
    import re

    return sorted(set(re.findall(r"ref\(\s*'([A-Za-z0-9_]+)'\s*\)", sql)))


def _yaml_set_description(text: str, model: str, description: str) -> str:
    import re

    lines = text.splitlines(keepends=True)
    start = next(i for i, l in enumerate(lines) if re.match(rf"^(\s*)- name:\s*{re.escape(model)}\s*$", l))
    indent = " " * (len(lines[start]) - len(lines[start].lstrip()) + 2)
    return "".join(lines[:start + 1] + [f"{indent}description: {yaml.safe_dump(description, width=10**6).strip()}\n"]
                   + lines[start + 1:])
