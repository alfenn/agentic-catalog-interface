"""Smoke tests against the committed stage-0/1 trial artifacts and exported 24-task tables."""

import unittest

from experiments.analysis.stage0 import load
from experiments.analysis.stage0.cost_behavior import generate as g


class CostBehaviorTests(unittest.TestCase):
    def test_coverage_and_luna_paired_outcomes(self):
        self.assertEqual(len(g.D), 192)
        tasks = {r['task'] for r in g.T}
        pairs = [(g.D[t, 'eager-luna']['reward'], g.D[t, 'selective-luna']['reward']) for t in tasks]
        self.assertEqual([pairs.count(x) for x in [('1', '1'), ('1', '0'), ('0', '1'), ('0', '0')]],
                         [9, 7, 1, 7])
        self.assertEqual(dict(g.lua_evidence()['selective-luna']),
                         {'required': 68, 'pre': 0, 'fetch_only': 33, 'cited': 26})

    def test_prefix_collision_is_not_an_exact_repeat(self):
        self.assertEqual(g.repeated_sequences('t_734cb1c97419', 'codex-sol'), [])
        self.assertIn((4, 46), g.repeated_sequences('t_b06fa4c49c1b', 'toolsonly-luna'))

    def test_premature_stop_and_pending_clean_counterexample(self):
        rows = {(r['task'], r['arm']): r for r in g.taxonomy()}
        self.assertTrue(rows['t_33e43a00a706', 'selective-luna']['premature_stop_candidate'])
        self.assertTrue(rows['t_d841ac719ab9', 'eager-luna']['pending_review'])
        self.assertEqual(rows['t_d841ac719ab9', 'selective-luna']['reward'], '1')

    def test_excerpt_indices_and_telemetry(self):
        g.validate_telemetry()
        row = g.R['t_33e43a00a706', 'selective-luna']
        transcript = load.jl(load.trace(row['dir'], 'steward/transcript.jsonl'))
        self.assertIn('required lineage and repository-history evidence was not available',
                      transcript[1]['content'])
        self.assertFalse(any(x['type'] == 'tool_call' for x in transcript))
        row = g.R['t_b06fa4c49c1b', 'toolsonly-luna']
        transcript = load.jl(load.trace(row['dir'], 'steward/transcript.jsonl'))
        self.assertIn('identical evidence was already delivered', transcript[47]['content'])


if __name__ == '__main__':
    unittest.main()
