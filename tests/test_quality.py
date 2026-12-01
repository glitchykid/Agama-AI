"""Regression coverage for checkpoint policies and the semantic completion gate."""

import json
from pathlib import Path
import unittest

from backend.agent import AgentTask, advance
from backend.providers import Reply
from backend.request_review import check_request
from contracts.v1.contract import PlanError
from contracts.v2 import agent_contract as ac, quality
from test_agent import CFG, ROW, TARGET, action, client, ready, submit

ROOT = Path(__file__).resolve().parents[1]
CLEAN = dict(
    ROW, health=dict.fromkeys(quality.HEALTH, 0), contacts=[], unchecked_contacts=[], primitive_profile="cube"
)
MEASURE = {"tool": "object.measure", "args": {"object": "stand"}}


class QualityTests(unittest.TestCase):
    def test_quality_copy_and_wire(self):
        self.assertEqual(
            (ROOT / "contracts/v2/quality.py").read_bytes(), (ROOT / "addon/agama_ai/quality.py").read_bytes()
        )
        ac.observations([ROW])
        ac.observations([CLEAN])
        other = dict(CLEAN, id="leg")
        for bad in (
            dict(CLEAN, health={}),
            dict(CLEAN, contacts=["stand"]),
            dict(CLEAN, contacts=["leg"]),
            dict(CLEAN, health=dict(CLEAN["health"], degenerate_faces=float("nan"))),
            dict(CLEAN, primitive_profile="guessed"),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ac.observations([bad, other])
        for bad in (["stand"], ["leg", "leg"], ["absent"]):
            with self.assertRaises(ValueError):
                ac.validate_targets([dict(TARGET, clear_of=bad), dict(TARGET, id="leg")])

    def test_joint_is_allowed_but_clearance_and_unchecked_pairs_block_completion(self):
        targets = [TARGET, dict(TARGET, id="leg")]
        rows = [dict(CLEAN, contacts=["leg"]), dict(CLEAN, id="leg", contacts=["stand"])]
        self.assertEqual(quality.assess(targets, rows), {})
        targets[0] = dict(TARGET, clear_of=["leg"])
        self.assertEqual(quality.assess(targets, rows), {"leg+stand/contacts": 1})
        unverified = [dict(r, unchecked_contacts=r["contacts"], contacts=[]) for r in rows]
        self.assertEqual(quality.assess(targets, unverified), {"leg+stand/unchecked_contacts": 1})

    def test_no_tradeoff_and_strict_repair_progress(self):
        initial = {"stand/size_z": 5, "stand/proportions": 1}
        self.assertIsNone(quality.compare(initial, {"stand/size_z": 3}, {"stand"}, "repair", {}, {}))
        for candidate in (initial, {"stand/size_z": 4, "stand/center_x": 0.1}):
            self.assertTrue(quality.compare(initial, candidate, {"stand"}, "repair", {}, {}))
        self.assertTrue(
            quality.compare(initial, {}, {"stand"}, "detail", {"front_iou": 0.85}, {"front_iou": 0.84})
        )
        self.assertTrue(quality.compare(initial, {}, {"stand"}, "detail", {"front_iou": 0.85}, {}))
        self.assertIsNone(quality.compare({"leg/missing": 1}, {"leg/size_y": 1}, set(), "blockout", {}, {}))
        self.assertTrue(
            quality.compare({"leg/missing": 1}, {"leg/loose_vertices": 1}, set(), "blockout", {}, {})
        )

    def test_service_rejects_an_unrestored_or_regressed_ack(self):
        from test_agent import DEMO

        item = submit(
            mode="brief", prompt="Resize stand to 1x1x2", editing=True, quality=True, observation=[CLEAN]
        )
        path = "/v2/tasks/" + item["job_id"]
        with client(None, DEMO) as api:
            api.post("/v2/tasks", json=item).raise_for_status()
            r = ready(api, path)
            self.assertEqual(r["decision"]["stage"], "repair")
            ack = {
                "revision": 1,
                "job_id": item["job_id"],
                "observation": [dict(CLEAN, size=[2, 1, 2])],
                "error": None,
            }
            self.assertEqual(
                api.post(path + "/feedback", json=ack).json()["detail"], "checkpoint_quality_rejected"
            )
            self.assertEqual(
                api.post(path + "/feedback", json=dict(ack, error="rejected")).json()["detail"],
                "checkpoint_not_restored",
            )
            self.assertEqual(api.post(path + "/feedback", json=dict(ack, observation=[ROW])).status_code, 422)
            api.post(
                path + "/feedback", json=dict(ack, observation=[dict(CLEAN, size=[1, 1, 2])])
            ).raise_for_status()


class Reviewer:
    def __init__(self, verdict):
        self.verdict = verdict
        self.inputs = []

    async def complete(self, guide, content):
        self.inputs.append(json.loads(content))
        value = (
            action("finish")
            if "curve.create" in guide
            else {"verdict": self.verdict, "evidence": "Inspect the handle."}
        )
        return Reply(json.dumps(value), 150, 50)


def task():
    return AgentTask(
        b"hash",
        "A stand with a handle",
        [CLEAN],
        True,
        [CLEAN],
        targets=[TARGET],
        detailed=True,
        quality_requested=True,
        revision=2,
    )


class ReviewTests(unittest.IsolatedAsyncioTestCase):
    async def test_completion_needs_a_supported_semantic_check(self):
        for verdict, status in (
            ("supported", "completed"),
            ("repairable", "failed"),
            ("uncertain", "failed"),
        ):
            provider, job = Reviewer(verdict), task()
            await advance(job, provider, CFG)
            self.assertEqual(job.state, status)
            self.assertEqual(job.request_check, verdict)
            self.assertEqual(provider.inputs[1]["request"], job.prompt)
            self.assertEqual(provider.inputs[1]["observation"], [CLEAN])
            self.assertGreater(job.followup_usd, 0)
            if verdict == "repairable":
                self.assertEqual(provider.inputs[-1]["request_evidence"], "Inspect the handle.")
            if status == "failed":
                self.assertEqual(job.error, "needs_review")

    async def test_review_budget_and_usage_are_enforced_before_acceptance(self):
        provider = Reviewer("invented")
        job = task()
        with self.assertRaises(PlanError) as cm:
            await check_request(job, provider, CFG, 0.2, 0.001)
        self.assertEqual(cm.exception.code, "cost_budget")
        self.assertFalse(provider.inputs)
        with self.assertRaises(PlanError) as cm:
            await check_request(job, provider, CFG, 0.2, 0.08)
        self.assertEqual(cm.exception.code, "invalid_request_review")
        self.assertEqual(job.input_tokens, 150)

    async def test_detail_cannot_bypass_repair_cap(self):
        class Detail:
            async def complete(self, guide, content):
                return Reply(json.dumps(action("detail", MEASURE)), 10, 10)

        job = task()
        job.repairs = quality.MAX_REPAIRS
        job.observation = [dict(CLEAN, size=[0.5, 1, 1])]
        await advance(job, Detail(), CFG)
        self.assertEqual((job.error, job.repairs, job.revision), ("repair_budget", 3, 2))
