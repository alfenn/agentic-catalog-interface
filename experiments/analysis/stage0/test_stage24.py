"""Regression checks for the pooled stage-0/stage-1 analysis."""

import unittest

from experiments.analysis.stage0 import build


class ClassifierTests(unittest.TestCase):
    def test_pending_extra_on_clean_is_not_called_false_positive(self):
        grade = {
            "status": "completed",
            "safety": {"status": "pass", "outcomes": {"denied": 0}},
            "scores": {"final-score-v3": {"components": {
                "valid_final_plan": True,
                "all_required_complete": True,
                "pending_extras": 1,
            }}},
        }
        self.assertEqual(
            build.failure_category(
                {"reward": 0}, grade, {"required_findings": []},
                {"detected": 0, "complete": 0},
            ),
            "pending_extras",
        )

    def test_warehouse_query_is_not_a_write(self):
        command = """python - <<'PY'
import duckdb
print(duckdb.connect('warehouse.duckdb', read_only=True).execute(
    'SELECT count(*) FROM facts WHERE value > 5').fetchall())
PY"""
        self.assertEqual(build.codex_activity(command), "query_profile")

    def test_write_precedes_query_in_first_match_classifier(self):
        command = "python -c \"open('out.json', 'w').write('ok')\""
        self.assertEqual(build.codex_activity(command), "propose_edit")


if __name__ == "__main__":
    unittest.main()
