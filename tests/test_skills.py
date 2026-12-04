"""Regression tests for declarative compilation, review transitions and privacy."""

from dataclasses import replace
import os
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend.experience import Store, signature, versions
from backend.skill_lab import runtime, trials
from backend.skill_registry import Registry
from backend.task_planner import dimensional_decision
from contracts.v2.agent_contract import validate_decision
from backend.skills import CREATE, TRANSFORM, IDENTITY, compose, discover, expand
from test_agent import DecisionDouble, DEMO, TARGET, action, ready, submit
from test_backend import client

RECIPE = dict(schema=1, shape="cube", operations=[CREATE, TRANSFORM], optimize=False)


def invocation(ref="s1", part="stand", slots=None):
    return {
        "tool": "skill.apply",
        "args": {
            "skill": ref,
            "part": part,
            "parameters": [IDENTITY] if slots is None else slots,
        },
    }


class SkillTests(unittest.TestCase):
    def test_dimensional_planner_preserves_scope_for_mixed_and_composed_parts(self):
        for catalog in ({"s1": RECIPE}, {"s1": RECIPE, "s2": dict(RECIPE, shape="cylinder")}):
            brief = "Gauge: bracket cube 0.3x0.4x0.5 at 0,0,1; drum cylinder 1x1x1 at 0,0,0"
            state = dict(prompt=brief, initial=[], observation=[], targets=[], detailed=False,
                         available_skills=catalog, quality_requested=True)
            action = dimensional_decision(state)
            self.assertEqual(action["steps"][0]["parts"], ["bracket", "drum"])
            action["commands"], uses = compose(action["commands"], catalog)
            self.assertEqual(len(uses), len(catalog))
            validate_decision(action, [])

    def test_discovery_abstraction_and_boundaries(self):
        commands = expand(RECIPE, "private_source", [IDENTITY])
        commands += [
            {
                "tool": "mesh.inset",
                "args": {"object": "private_source", "face": 2, "thickness": 0.02},
            },
            {
                "tool": "mesh.extrude",
                "args": {"object": "another", "face": 3, "distance": 0.1},
            },
        ]
        hits = discover([dict(commands=commands, error=None)])
        self.assertEqual(
            hits,
            {
                ("cube", (CREATE, TRANSFORM)),
                ("cube", (CREATE, TRANSFORM, "mesh.inset")),
            },
        )
        self.assertFalse(discover([dict(commands=commands, error="rolled_back")]))

    def test_typed_composition_and_optimization(self):
        catalog = {
            "s1": dict(RECIPE, optimize=True),
            "s2": dict(RECIPE, shape="cylinder"),
        }
        output, used = compose([invocation(), invocation("s2", "foot")], catalog)
        self.assertEqual([c["tool"] for c in output], [CREATE, CREATE, TRANSFORM])
        self.assertEqual([u["part"] for u in used], ["stand", "foot"])
        for invalid in (
            invocation("other"),
            invocation(part="../"),
            invocation(slots=[{"object": "other"}]),
            invocation(slots=[dict(IDENTITY, scale=[float("nan"), 1, 1])]),
        ):
            with self.assertRaises(ValueError):
                compose([invalid], catalog)
        with self.assertRaises(ValueError):
            compose([invocation("s2")] * 17, catalog)
        for recipe in (
            dict(RECIPE, operations=[CREATE, "skill.apply"]),
            dict(RECIPE, code="anything"),
        ):
            with self.assertRaises(ValueError):
                expand(recipe, "part", [IDENTITY])
        chain = dict(RECIPE, operations=[CREATE, TRANSFORM, TRANSFORM], optimize=True)
        for case in trials(chain, dict(chain, optimize=False)):
            self.assertLess(len(case["candidate"]), len(case["reference"]))


@unittest.skipUnless(os.getenv("AGAMA_TEST_PRIVATE_DB") == "1", "requires disposable PostgreSQL")
class RegistryTests(unittest.TestCase):
    def test_private_lifecycle_live_adapter_and_regression_veto(self):
        store = Store(os.environ["AGAMA_DATABASE_URL"])
        reg = Registry(store)
        owner, other = uuid4().hex, uuid4().hex
        cfg = replace(
            DEMO,
            provider="compatible",
            input_rate=1,
            output_rate=1,
            owner=owner,
            database_url=store.dsn,
        )
        trace = [dict(commands=expand(RECIPE, "private_part", [IDENTITY]), error=None)]
        keys = [uuid4().hex, uuid4().hex]
        for key in keys:
            store.put(
                owner,
                dict(
                    task=key,
                    category="display",
                    versions=versions(cfg),
                    editing=False,
                    budget=None,
                    strategy={"stages": [], "measured_unit_extents": {}},
                    eligible=True,
                    evidence={"trace": trace},
                ),
            )
            store.rate(owner, key, 5, 1)
        self.assertFalse(reg.discover(owner))
        provider = DecisionDouble(action("blockout", invocation("unused"), targets=[TARGET]))
        with client(provider, cfg) as api:
            for index, key in enumerate(keys):
                path = f"/v1/experience/{key}/skill-consent"
                self.assertEqual(api.put(path, json={"allowed": 1}).status_code, 422)
                self.assertEqual(api.put(path, json={"allowed": True}).json(), {"allowed": True})
                if not index:
                    self.assertFalse(reg.discover(owner))
            (only,) = reg.inspect(owner)
            ref = only["id"]
            self.assertFalse(reg.discover(owner))
            self.assertFalse(reg.inspect(other))
            with self.assertRaises(KeyError):
                store.grant_skills(other, key, True)
            with self.assertRaises(ValueError):
                reg.publish(owner, ref, "reviewer")

            def cat():
                return reg.catalog(owner, "display", cfg, False, None)

            self.assertFalse(cat())

            def verdict(recipe, old, blender):
                return dict(passed=True, runtime=runtime(), candidate=signature(recipe))

            with patch("backend.skill_registry.experiment", side_effect=verdict):
                reg.evaluate(owner, ref, None)
                reg.publish(owner, ref, "fixture reviewer")
                upgrade = reg.optimize(owner, ref)
                reg.evaluate(owner, upgrade, None)
            # Failed repeat evaluation clears any prior passing result.
            with patch(
                "backend.skill_registry.experiment",
                side_effect=ValueError("fixture regression"),
            ):
                with self.assertRaises(ValueError):
                    reg.evaluate(owner, upgrade, None)
            with self.assertRaises(ValueError):
                reg.publish(owner, upgrade, "fixture reviewer")
            self.assertEqual(set(cat()), {f"s{ref}"})
            with patch("backend.skill_registry.experiment", side_effect=verdict):
                reg.evaluate(owner, upgrade, None)
                reg.publish(owner, upgrade, "fixture reviewer")
            self.assertEqual(reg.rollback(owner, upgrade, "fixture reviewer"), ref)
            self.assertEqual(set(cat()), {f"s{ref}"})
            provider.values = [action("blockout", invocation(f"s{ref}"), targets=[TARGET])]
            request = submit(
                quality=True,
                memory=dict(version=1, category="display", recall=True, capture=False),
            )
            api.post("/v2/tasks", json=request).raise_for_status()
            result = ready(api, "/v2/tasks/" + request["job_id"])
            self.assertEqual(result["decision"]["commands"], expand(RECIPE, "stand", [IDENTITY]))
            self.assertEqual(provider.states[0]["available_skills"], {f"s{ref}": RECIPE})
            self.assertNotIn("private_part", str(provider.states))
            api.put(path, json={"allowed": False}).raise_for_status()
            self.assertFalse(reg.inspect(owner))
            self.assertEqual(api.get("/v2/tasks/" + request["job_id"]).status_code, 404)
            store.grant_skills(owner, key, True)
            self.assertTrue(reg.discover(owner))
            store.rate(owner, key, 2, 2)
            self.assertFalse(reg.inspect(owner))
            store.rate(owner, key, 4, 3)
            self.assertTrue(reg.discover(owner))
            store.erase(owner, keys[0])
            self.assertFalse(reg.inspect(owner))
