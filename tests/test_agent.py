"""V2 protocol, bounded replanning and isolation checks without paid inference."""

import asyncio
from dataclasses import replace
import json
from pathlib import Path
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend.providers import Reply
from contracts.v2 import agent_contract as ac
from test_backend import CFG, client

ROOT = Path(__file__).resolve().parents[1]
DEMO = replace(CFG, provider="demo", input_rate=None, output_rate=None)
TARGET = {"id": "stand", "center": [0, 0, 0], "size": [1, 1, 1], "mirror_of": None}
ROW = {
    "id": "stand",
    "kind": "MESH",
    "center": [0, 0, 0],
    "size": [1, 1, 1],
    "location": [0, 0, 0],
    "scale": [1, 1, 1],
    "rotation": [0, 0, 0],
    "triangles": 12,
    "modified": False,
    "base_vertices": 8,
    "base_faces": 6,
    "face_normals": [[1, 0, 0]] * 6,
    "mirror_matches": [],
}
CREATE = {"tool": "primitive.create", "args": {"id": "stand", "shape": "cube"}}
BAD_FACE = {"tool": "mesh.extrude", "args": {"object": "stand", "face": 99, "distance": 0.04}}
BEVEL = {"tool": "modifier.bevel", "args": {"object": "stand", "width": 0.02, "segments": 2}}


def action(stage, *commands, targets=None):
    steps = [] if stage == "finish" else [{"stage": stage, "parts": ["stand"], "goal": "Fit the stand."}]
    if stage == "blockout":
        steps.append({"stage": "detail", "parts": ["stand"], "goal": "Finish the edges."})
    return {
        "stage": stage,
        "steps": steps,
        "reason": "Exercise measured planning.",
        "commands": list(commands),
        "targets": targets or [],
    }


def submit(mode="agent", **updates):
    return {
        "job_id": uuid4().hex,
        "mode": mode,
        "editing": False,
        "observation": [],
        "prompt": "Invent an asymmetric document stand",
        **updates,
    }


def ready(api, path):
    for _ in range(100):
        body = api.get(path).json()
        if body["status"] != "planning":
            return body
        time.sleep(0.005)
    raise AssertionError("Task stayed in planning")


class DecisionDouble:
    """Supply explicit test replies while recording the actual adapter input."""

    def __init__(self, *values):
        self.values = list(values)
        self.states = []

    async def complete(self, guide, content):
        assert "curve.create" in guide
        self.states.append(json.loads(content))
        value = self.values.pop(0)
        return Reply(json.dumps(value), 200, 100)


class AgentTests(unittest.TestCase):
    def test_scope_and_strict_vendored_contract(self):
        self.assertEqual(
            (ROOT / "contracts/v2/agent_contract.py").read_bytes(),
            (ROOT / "addon/agama_ai/agent_contract.py").read_bytes(),
        )
        for bad in [
            action("detail", CREATE),
            action("repair", {"tool": "mesh.delete", "args": {}}),
            action("detail", BEVEL, BEVEL),
            action("finish", BEVEL),
        ]:
            with self.assertRaises(ValueError):
                ac.validate_decision(bad, [ROW])
        with self.assertRaises(ValueError):
            ac.check_scope(action("detail", BEVEL)["steps"], [dict(TARGET, id="other")])
        for invalid in [
            dict(ROW, size=[float("nan"), 1, 1]),
            dict(ROW, modified=1),
            dict(ROW, triangles=24001),
            dict(ROW, mirror_matches=["stranger"]),
        ]:
            with self.assertRaises(ValueError):
                ac.observations([invalid])

    def test_dimensions_proportions_and_sampled_reflection(self):
        other = dict(ROW, id="twin", center=[1, 0, 0])
        row = dict(ROW, center=[-1, 0, 0], size=[0.5, 1, 1])
        targets = [
            dict(TARGET, center=[-1, 0, 0], mirror_of="twin"),
            dict(TARGET, id="twin", center=[1, 0, 0]),
        ]
        self.assertEqual(
            ac.deviations(targets, [row, other]),
            ["stand: dimensions", "stand: proportions", "stand: symmetry"],
        )
        self.assertEqual(ac.deviations(targets, [dict(row, size=[1, 1, 1]), other]), ["stand: symmetry"])
        self.assertFalse(ac.deviations(targets, [dict(row, size=[1, 1, 1], mirror_matches=["twin"]), other]))

    def test_feedback_drives_changes_and_failed_strategy_is_not_replayed(self):
        failed = action("detail", BAD_FACE)
        provider = DecisionDouble(
            action("blockout", CREATE, targets=[TARGET]),
            failed,
            failed,
            action("detail", BEVEL),
            action("finish"),
        )
        item = submit()
        key = item["job_id"]
        path = "/v2/tasks/" + key
        with client(provider) as api:
            self.assertEqual(api.post("/v2/tasks", json=item).status_code, 202)
            step = ready(api, path)
            self.assertEqual(step["revision"], 1)
            self.assertEqual([s["stage"] for s in step["decision"]["steps"]], ["blockout", "detail"])
            self.assertEqual(api.post("/v2/tasks", json=item).json()["revision"], 1)
            self.assertEqual(api.post("/v2/tasks", json={**item, "prompt": "changed"}).status_code, 409)
            ack = {"job_id": key, "revision": 1, "observation": [ROW], "error": None}
            self.assertEqual(api.post(path + "/feedback", json={**ack, "observation": []}).status_code, 409)
            api.post(path + "/feedback", json=ack).raise_for_status()
            self.assertEqual(ready(api, path)["decision"], failed)
            api.post(path + "/feedback", json=ack).raise_for_status()
            self.assertEqual(api.post(path + "/feedback", json={**ack, "error": "late"}).status_code, 409)
            error = "Step 0 mesh.extrude: Face index exceeds the current base mesh"
            api.post(path + "/feedback", json={**ack, "revision": 2, "error": error}).raise_for_status()
            step = ready(api, path)
            self.assertEqual(step["decision"]["commands"], [BEVEL])
            self.assertEqual(provider.states[2]["last_error"], error)
            self.assertEqual(provider.states[1]["previous_plan"], action("blockout", CREATE)["steps"])
            self.assertEqual(provider.states[2]["observation"], [ROW])
            self.assertIn("Change the batch", provider.states[3]["history"][-1]["rejected"])
            api.post(
                path + "/feedback", json={**ack, "revision": 3, "observation": [dict(ROW, modified=True)]}
            ).raise_for_status()
            final = ready(api, path)
            self.assertEqual(final["status"], "completed")
            self.assertEqual(final["usage"]["calls"], 5)
            self.assertAlmostEqual(final["usage"]["estimated_usd"], 0.006)

    def test_completion_requires_accepted_measurements_and_detail(self):
        fake = DecisionDouble(
            action("blockout", CREATE, targets=[TARGET]),
            action("finish"),
            action("detail", BEVEL),
            *[action("finish")] * ac.MAX_ROUNDS,
        )
        item = submit()
        path = "/v2/tasks/" + item["job_id"]
        with client(fake) as api:
            api.post("/v2/tasks", json=item).raise_for_status()
            ready(api, path)
            ack = {
                "job_id": item["job_id"],
                "revision": 1,
                "observation": [dict(ROW, size=[0.1, 1, 1])],
                "error": None,
            }
            api.post(path + "/feedback", json=ack).raise_for_status()
            self.assertEqual(ready(api, path)["decision"]["stage"], "detail")
            api.post(path + "/feedback", json={**ack, "revision": 2}).raise_for_status()
            result = ready(api, path)
            self.assertEqual(result["error"], "iteration_budget")
            self.assertEqual(result["usage"]["calls"], ac.MAX_ROUNDS)

    def test_live_requires_usage_and_estimated_budget_before_call(self):
        for cfg, code in [
            (replace(CFG, input_rate=None), "rates_required"),
            (replace(CFG, output_rate=1000), "cost_budget"),
        ]:
            fake = DecisionDouble()
            item = submit()
            with client(fake, cfg) as api:
                api.post("/v2/tasks", json=item).raise_for_status()
                self.assertEqual(ready(api, "/v2/tasks/" + item["job_id"])["error"], code)
                self.assertEqual(fake.states, [])

        class Unmetered:
            async def complete(self, guide, content):
                return Reply("{}", None, None)

        item = submit()
        with client(Unmetered()) as api:
            api.post("/v2/tasks", json=item).raise_for_status()
            self.assertEqual(ready(api, "/v2/tasks/" + item["job_id"])["error"], "usage_missing")

    def test_admission_cancellation_and_timeout(self):
        class Waiting:
            async def complete(self, guide, content):
                await asyncio.sleep(10)

        item = submit()
        path = "/v2/tasks/" + item["job_id"]
        with client(Waiting()) as api:
            self.assertEqual(api.post("/v2/tasks", json=item, headers={"Authorization": ""}).status_code, 401)
            self.assertEqual(api.post("/v2/tasks", json={**item, "editing": True}).status_code, 422)
            self.assertEqual(api.post("/v2/tasks", json={**item, "mode": "brief"}).status_code, 409)
            api.post("/v2/tasks", json=item).raise_for_status()
            self.assertEqual(api.delete(path).json()["status"], "cancelled")
            self.assertEqual(ready(api, path)["status"], "cancelled")
        item = submit(mode="brief", prompt="Stand: stand cube 1x1x1 at 0,0,0")
        path = "/v2/tasks/" + item["job_id"]
        with client(None, DEMO) as api:
            api.post("/v2/tasks", json=item).raise_for_status()
            self.assertEqual(ready(api, path)["status"], "awaiting_blender")
            with patch("backend.agent.MAX_SECONDS", 0):
                self.assertEqual(ready(api, path)["error"], "task_timeout")
