import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).parent))
spec = importlib.util.spec_from_file_location("citation_counterfactual", Path(__file__).with_name("counterfactual.py"))
counterfactual = importlib.util.module_from_spec(spec)
spec.loader.exec_module(counterfactual)


def test_eight_reviewed_cases_override_only_their_own_citations_and_restore():
    calls = []

    def resolver(citation, bundle, commands):
        calls.append(dict(citation))
        return {"status": "resolved" if citation.get("excerpt") else "exists"}

    module = SimpleNamespace(resolve_citation=resolver)
    targets = [{"kind": "file", "ref": f"file-{i}", "fact": "claim"} for i in range(8)]
    non_supporting = {"kind": "file", "ref": "other", "fact": "claim"}
    corrections = {id(c): (f"C{i:04d}", "verbatim") for i, c in enumerate(targets)}
    with counterfactual.override_resolution(module, corrections) as used:
        assert module.resolve_citation(non_supporting, None, [])["status"] == "exists"
        for citation in targets:
            assert module.resolve_citation(citation, None, [])["status"] == "resolved"
        assert len(used) == 8
    assert module.resolve_citation is resolver
    assert all("excerpt" not in c for c in targets)
    assert calls[0] == non_supporting


def test_override_restores_resolver_even_on_exception():
    def resolver(citation, *_):
        return {"status": "exists"}

    module = SimpleNamespace(resolve_citation=resolver)
    citation = {"kind": "file", "fact": "text"}
    with pytest.raises(ValueError, match="does not resolve"):
        with counterfactual.override_resolution(module, {id(citation): ("C1", "text")}):
            module.resolve_citation(citation, None, [])
    assert module.resolve_citation is resolver


def test_excerpts_must_match_same_file_and_exact_successful_command():
    def file_text(_, ref):
        return ("actual source text", "x") if ref == "x" else (None, "")

    module = SimpleNamespace(MIN_EXCERPT=4, _file_text=file_text)
    bundle = SimpleNamespace(command_replay=[{"command": "query", "exit_code": 0, "output": "actual output"}])
    counterfactual.checked_excerpt(module, bundle, {"kind": "file", "ref": "x"}, "source", "C1")
    with pytest.raises(ValueError, match="same referenced file"):
        counterfactual.checked_excerpt(module, bundle, {"kind": "file", "ref": "y"}, "source", "C1")
    counterfactual.checked_excerpt(module, bundle, {"kind": "command", "ref": "query"}, "output", "C2")
    with pytest.raises(ValueError, match="exact successful"):
        counterfactual.checked_excerpt(module, bundle, {"kind": "command", "ref": "query different"}, "output", "C2")
