"""Unit checks for atlas sharing rules, budget allocation and agent quality gates."""

import unittest

from addon.agama_ai.game_checks import atlas_metrics, require_atlas, triangle_limits
from contracts.v2 import quality
from test_agent import ROW, TARGET, client, submit, DEMO
from contracts.v2.agent_contract import validate_decision
from test_agent import action


class GameTests(unittest.TestCase):
    def test_uv_density_in_metres_and_boundary_contacts(self):
        a = [(0, 0), (1, 0), (1, 1)]
        b = [(0, 0), (1, 1), (0, 1)]
        report = atlas_metrics([a, b], [2, 2], 256, 128)
        require_atlas(report)
        self.assertEqual((report["min_px_per_m"], report["coverage"]), (128, 1))
        with self.assertRaises(ValueError):
            require_atlas(atlas_metrics([a], [2], 256, 150))

    def test_only_explicit_identical_stacks_are_allowed(self):
        a = [(0, 0), (1, 0), (0, 1)]
        b = list(reversed(a))
        require_atlas(atlas_metrics([a, b], [1, 1], 64, 1, [42, 42]))
        for triangles, tags in (
            ([a, b], [0, 0]),
            ([a, b], [1, 2]),
            ([a, [(0, 0), (0.3, 0), (0, 0.3)]], [1, 1]),
        ):
            with self.assertRaises(ValueError):
                require_atlas(atlas_metrics(triangles, [1, 1], 64, 1, tags))
        for bad in ([(0, 0)] * 3, [(0, 0), (1, 0), (1, 1.2)], [(0, 0), (float("nan"), 1), (1, 0)]):
            with self.assertRaises(ValueError):
                require_atlas(atlas_metrics([bad], [1], 64, 0))

    def test_proportional_allocations_preserve_minimal_parts(self):
        self.assertEqual(triangle_limits([528, 12], 300), [288, 12])
        self.assertEqual(triangle_limits([2, 12], 50), [2, 12])
        with self.assertRaises(ValueError):
            triangle_limits([20, 20, 20], 10)
        for limit in range(12, 250):
            value = triangle_limits([12, 38, 200], limit)
            self.assertEqual(sum(value), limit)
            self.assertTrue(all(4 <= n <= cap for n, cap in zip(value, [12, 38, 200])))

    def test_agent_budget_requires_evaluated_feedback(self):
        before = quality.assess([TARGET], [dict(ROW, triangles=92)], 32)
        self.assertEqual(before, {"asset/triangle_budget": 60})
        after = quality.assess([TARGET], [dict(ROW, triangles=28)], 32)
        self.assertIsNone(quality.compare(before, after, {"stand"}, "repair", {}, {}))
        self.assertTrue(quality.compare(after, before, {"stand"}, "detail", {}, {}))
        for ratio in (-1, 1, float("nan"), True):
            with self.assertRaises(ValueError):
                validate_decision(
                    action(
                        "repair", {"tool": "modifier.decimate", "args": {"object": "stand", "ratio": ratio}}
                    ),
                    [ROW],
                )
        with client(None, DEMO) as api:
            for cap in (0, 24001, True, 4.5):
                self.assertEqual(
                    api.post(
                        "/v2/tasks", json=submit(mode="brief", quality=True, triangle_budget=cap)
                    ).status_code,
                    422,
                )
