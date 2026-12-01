"""Exercise visual evidence, advisory output and protocol admission without paid inference."""

import base64
from dataclasses import replace
import json
import unittest

import httpx

from backend import vision
from backend.agent import AgentTask
from backend.providers import ChatProvider
from contracts.v1.contract import PlanError
from test_agent import CFG, ROW, TARGET, CREATE, BEVEL, DecisionDouble, action, client, ready, submit


def rectangle(x0, y0, x1, y1):
    return b"".join(
        bytes([180 if x0 <= x < x1 and y0 <= y < y1 else 24]) * 3 for y in range(128) for x in range(128)
    )


FRONT = rectangle(12, 55, 116, 73)
REF = rectangle(49, 8, 79, 120)
IMAGES = {**dict.fromkeys(vision.VIEWS, FRONT), "reference": REF}
WIRE = {k: base64.b64encode(v).decode() for k, v in IMAGES.items()}
SUGGESTION = {
    "category": "style",
    "view": "material",
    "evidence": "The corners appear square.",
    "recommendation": "Compare a small bevel against the requested rounded profile.",
}


class VisualTests(unittest.IsolatedAsyncioTestCase):
    def test_defect_scenarios(self):
        partner = dict(TARGET, id="right", center=[1, 0, 0], mirror_of="stand")
        missing = dict(TARGET, id="handle")
        job = AgentTask(
            b"",
            "Stand with a handle and mirrored supports",
            [],
            False,
            [dict(ROW, size=[1, 2, 1]), dict(ROW, id="right", center=[1.5, 0, 0])],
            targets=[TARGET, partner, missing],
        )
        findings = vision.measured(job, IMAGES)
        self.assertTrue(
            {"proportions", "missing", "symmetry", "reference"} <= {f["category"] for f in findings}
        )
        self.assertTrue(all(f["recommendation"] for f in findings))
        equal = vision.measured(job, {**IMAGES, "reference": FRONT})
        self.assertFalse(any(f["category"] == "reference" for f in equal))

    async def test_real_adapter_image_message_and_budget(self):
        sent = []

        def upstream(request):
            sent.append(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"content": json.dumps({"findings": [SUGGESTION]})},
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 500, "completion_tokens": 120},
                },
            )

        job = AgentTask(b"", "Rounded stand", [], False, [ROW], targets=[TARGET])
        for kind in ("openai", "compatible"):
            cfg = replace(CFG, provider=kind, input_rate=0.25, output_rate=0.5)
            async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as connection:
                provider = ChatProvider(cfg, connection)
                with self.assertRaisesRegex(ValueError, "budget"):
                    await vision.critique(job, provider, cfg, IMAGES, 0)
                count = len(sent)
                report = await vision.critique(job, provider, cfg, IMAGES, 0.2)
                self.assertEqual(len(sent), count + 1)
                self.assertEqual(report["advisory"], [SUGGESTION])
                parts = sent[-1]["messages"][1]["content"]
                urls = [p["image_url"]["url"] for p in parts if p["type"] == "image_url"]
                self.assertEqual(len(urls), 5)
                for url, img in zip(urls, IMAGES.values()):
                    self.assertEqual(base64.b64decode(url.split(",")[1]), vision.png(img))
        self.assertEqual(job.input_tokens, 1000)

    def test_agent_receives_review_once_and_images_stay_out_of_history(self):
        class Model(DecisionDouble):
            async def complete(self, guide, content):
                if isinstance(content, list):
                    from backend.providers import Reply

                    self.vision_calls += 1
                    return Reply(json.dumps({"findings": [SUGGESTION]}), 50, 15)
                return await super().complete(guide, content)

        model = Model(action("blockout", CREATE, targets=[TARGET]), action("detail", BEVEL), action("finish"))
        model.vision_calls = 0
        with client(model) as api:
            item = submit(review_requested=True)
            path = "/v2/tasks/" + item["job_id"]
            api.post("/v2/tasks", json=item).raise_for_status()
            ready(api, path)
            ack = {"job_id": item["job_id"], "revision": 1, "observation": [ROW], "error": None}
            self.assertEqual(api.post(path + "/feedback", json=ack).status_code, 422)
            self.assertEqual(
                api.post(path + "/feedback", json={**ack, "images": {"front_clay": "bad"}}).status_code, 422
            )
            ack["images"] = WIRE
            api.post(path + "/feedback", json=ack).raise_for_status()
            ready(api, path)
            api.post(path + "/feedback", json=ack).raise_for_status()
            self.assertEqual(model.vision_calls, 1)
            self.assertEqual(model.states[-1]["visual_review"]["advisory"], [SUGGESTION])
            self.assertNotIn(WIRE["front_clay"], json.dumps(model.states[-1]))
            ack.update(revision=2, observation=[dict(ROW, modified=True)])
            self.assertEqual(api.post(path + "/feedback", json=ack).status_code, 422)
            del ack["images"]
            api.post(path + "/feedback", json=ack).raise_for_status()
            self.assertEqual(ready(api, path)["status"], "completed")

    def test_reject_image_urls_and_unstructured_advice(self):
        with self.assertRaises(ValueError):
            vision.frames({**WIRE, "wire": "https://example.invalid/image.png"})
        for item in [
            dict(SUGGESTION, view="other"),
            dict(SUGGESTION, command="tool"),
            dict(SUGGESTION, evidence=""),
        ]:
            with self.assertRaises(PlanError):
                vision.validate_critique(json.dumps({"findings": [item]}).encode(), IMAGES)
