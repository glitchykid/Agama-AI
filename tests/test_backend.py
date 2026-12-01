import asyncio
import json
from pathlib import Path
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx

from addon.agama_ai.remote import validate_reply
from addon.agama_ai.contract import PlanError
from backend.api import create_app
from backend.providers import AIProvider, ChatProvider, ProviderError, Reply
from backend.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
PLAN = (ROOT / "contracts/v1/example.json").read_text()
TOKEN = "a" * 48
CFG = Settings(TOKEN, "compatible", "test-model", "https://provider.invalid/v1", "test", 2, 8)
SUMMARY = {"vertices": 8, "edges": 12, "polygons": 6, "triangles": 12, "dimensions": [1., 1., 1.]}


def spec():
    return {"job_id": uuid4().hex, "mode": "live", "prompt": "A striped planter", "inspection": [SUMMARY]}


class Stub:
    """Transport test double. Its output has no relationship to the prompt."""
    def __init__(self, plan=PLAN, delay=0, finish="stop"):
        self.calls = []
        self.plan_text, self.delay, self.finish = plan, delay, finish

    async def plan(self, prompt, inspection):
        self.calls.append((prompt, inspection))
        await asyncio.sleep(self.delay)
        return Reply(self.plan_text, 150, 100, self.finish)


def client(provider: AIProvider, config=CFG, peer="127.0.0.1"):
    return TestClient(create_app(config, provider), base_url="http://127.0.0.1",
                      client=(peer, 45000), headers={"Authorization": "Bearer " + TOKEN})


def finish(api, key):
    for _ in range(100):
        body = api.get("/v1/jobs/" + key).json()
        if body["status"] != "planning":
            return body
        time.sleep(0.005)
    raise AssertionError("Job did not finish")


class BackendTests(unittest.TestCase):
    def test_contract_copies_and_registry_documentation(self):
        self.assertEqual((ROOT / "contracts/v1/contract.py").read_text(encoding="utf-8"),
                         (ROOT / "addon/agama_ai/contract.py").read_text(encoding="utf-8"))
        from contracts.v1.contract import TOOLS
        reference = (ROOT / "contracts/v1/README.md").read_text(encoding="utf-8")
        for tool in TOOLS:
            self.assertIn(f"`{tool}`", reference)

    def test_auth_loopback_browser_and_limits(self):
        item = spec()
        with client(Stub()) as api:
            for headers, status in [({"Authorization": ""}, 401), ({"Host": "example.org"}, 403),
                                    ({"Origin": "http://127.0.0.1"}, 403), ({"X-Forwarded-For": "x"}, 403)]:
                self.assertEqual(api.post("/v1/jobs", json=item, headers=headers).status_code, status)
            for change in ({"mode": "demo"}, {"extra": 1}, {"prompt": " "}, {"inspection": [{"name": "x"}]},
                           {"job_id": "x"}, {"inspection": [SUMMARY] * 2}, {"inspection": [{**SUMMARY, "edges": True}]}):
                self.assertIn(api.post("/v1/jobs", json={**item, **change}).status_code, (409, 422))
            h = {"Content-Type": "application/json"}
            self.assertEqual(api.post("/v1/jobs", content=b" " * 8193, headers=h).status_code, 413)
            self.assertEqual(api.post("/v1/jobs", content=b'{"a":1,"a":2}', headers=h).status_code, 422)
        with client(Stub(), peer="192.0.2.1") as api:
            self.assertEqual(api.post("/v1/jobs", json=item).status_code, 403)

    def test_idempotency_measurement_and_client_preflight(self):
        provider = Stub()
        item = spec()
        with client(provider) as api:
            key = item["job_id"]
            self.assertEqual(api.post("/v1/jobs", json=item).status_code, 202)
            reply = finish(api, key)
            payload, usage = validate_reply(reply, key, "live")
            self.assertEqual(payload.decode(), PLAN)
            self.assertEqual(usage["input_tokens"], 150)
            self.assertAlmostEqual(usage["estimated_usd"], 0.0011)
            self.assertGreaterEqual(usage["elapsed_ms"], 0)
            self.assertEqual(api.post("/v1/jobs", json=item).json(), reply)
            self.assertEqual(len(provider.calls), 1)
            self.assertEqual(provider.calls[0], (item["prompt"], [SUMMARY]))
            self.assertEqual(api.post("/v1/jobs", json={**item, "prompt": "different"}).status_code, 409)
            for edit in ({"version": True}, {"job_id": uuid4().hex}, {"provider": "demo"},
                         {"plan": '{"version":1,"commands":[]}'}, {"usage": {}}, {"extra": True}):
                with self.assertRaises(PlanError):
                    validate_reply({**reply, **edit}, key, "live")

    def test_cancellation_and_rate_limits(self):
        provider = Stub(delay=20)
        with client(provider) as api:
            first, second = spec(), spec()
            for item in (first, second):
                self.assertEqual(api.post("/v1/jobs", json=item).status_code, 202)
            self.assertEqual(api.post("/v1/jobs", json=spec()).status_code, 429)
            for item in (first, second):
                path = "/v1/jobs/" + item["job_id"]
                self.assertEqual(api.delete(path).json()["status"], "cancelled")
                self.assertIsNone(api.get(path).json()["plan"])
            for _ in range(4):
                item = spec()
                self.assertEqual(api.post("/v1/jobs", json=item).status_code, 202)
                api.delete("/v1/jobs/" + item["job_id"])
            self.assertEqual(api.post("/v1/jobs", json=spec()).status_code, 429)

    def test_invalid_model_results_still_record_reported_usage(self):
        for provider, code in [(Stub("bad"), "invalid_model_plan"),
                               (Stub(finish="length"), "model_incomplete"),
                               (Stub('{"version":1,"commands":[{"tool":"collection.create","args":{"id":"a"}}]}'),
                                "model_created_no_mesh")]:
            with client(provider) as api:
                item = spec()
                api.post("/v1/jobs", json=item)
                result = finish(api, item["job_id"])
                self.assertEqual((result["status"], result["error"], result["plan"]), ("failed", code, None))
                self.assertEqual(result["usage"]["output_tokens"], 100)

    def test_config_has_no_implicit_live_fallback(self):
        with patch.dict("os.environ", {"AGAMA_DEV_TOKEN": TOKEN, "AGAMA_PROVIDER": "openai"}, clear=True):
            with self.assertRaises(ValueError):
                Settings.from_env()
        with patch.dict("os.environ", {"AGAMA_DEV_TOKEN": TOKEN, "AGAMA_PROVIDER": "compatible",
                        "AGAMA_BASE_URL": "http://remote.invalid/v1", "AGAMA_MODEL": "x"}, clear=True):
            with self.assertRaises(ValueError):
                Settings.from_env()


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_adapter_wire_shape_retry_and_usage(self):
        calls = []

        def upstream(req):
            calls.append(req)
            if len(calls) == 1:
                return httpx.Response(429)
            return httpx.Response(200, json={"choices": [{"message": {"content": PLAN}, "finish_reason": "stop"}],
                                              "usage": {"prompt_tokens": 44, "completion_tokens": 28}})

        for name in ("openai", "compatible"):
            calls.clear()
            settings = Settings(TOKEN, name, "chosen-model", "https://example.invalid/v1", "test-secret")
            async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as connection:
                reply = await ChatProvider(settings, connection).plan("A small stool", [SUMMARY])
            self.assertEqual((reply.plan, reply.input_tokens, reply.output_tokens), (PLAN, 44, 28))
            self.assertEqual(len(calls), 2)
            req = calls[-1]
            self.assertEqual(req.url.path, "/v1/chat/completions")
            data = json.loads(req.content)
            self.assertIn("primitive.create", data["messages"][0]["content"])
            self.assertEqual(json.loads(data["messages"][1]["content"])["scene_inspector"], [SUMMARY])
            self.assertIn("max_completion_tokens" if name == "openai" else "max_tokens", data)
            self.assertEqual(req.headers["Authorization"], "Bearer test-secret")

    async def test_timeout_not_resubmitted_and_malformed_envelopes(self):
        def slow(_request):
            raise httpx.ReadTimeout("test")
        for handler, code in [(slow, "provider_timeout"), (lambda r: httpx.Response(401), "provider_credentials"),
                              (lambda r: httpx.Response(200, content=b"{}"), "provider_response_invalid"),
                              (lambda r: httpx.Response(200, content=b" " * 200000), "provider_response_too_large")]:
            async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as connection:
                with self.assertRaisesRegex(ProviderError, code):
                    await ChatProvider(CFG, connection).plan("test", [])
