"""Privacy, review and retrieval regression checks. SQL tests use check_memory's disposable database."""

from dataclasses import replace
import hashlib
import os
import unittest
from uuid import uuid4
from unittest.mock import patch
import json

from backend.agent import AgentTask
from backend.experience import Store, episode, versions
from backend.memory_api import consent
from backend.settings import Settings
from test_agent import DEMO, ROW, TARGET, CREATE, action, ready, DecisionDouble, submit
from test_backend import client


class EvidenceTests(unittest.TestCase):
    def test_configured_principals_and_rotation(self):
        first, second = "x" * 40, "y" * 40
        env = dict(
            AGAMA_PROVIDER="demo",
            AGAMA_DEV_TOKEN=first,
            AGAMA_MEMORY_OWNER="alice",
            AGAMA_DATABASE_URL="test",
            AGAMA_EXTRA_PAIRINGS=json.dumps({"bob": second}),
        )
        with patch.dict(os.environ, env, clear=True):
            cfg = Settings.from_env()
            self.assertEqual(cfg.principal("Bearer " + second), "bob")
            self.assertIsNone(cfg.principal(second))
            os.environ["AGAMA_DEV_TOKEN"] = "z" * 40
            self.assertEqual(Settings.from_env().principal("Bearer " + "z" * 40), "alice")
            self.assertIsNone(Settings.from_env().principal("Bearer " + first))
            os.environ["AGAMA_EXTRA_PAIRINGS"] = json.dumps({"bob": "z" * 40})
            with self.assertRaises(ValueError):
                Settings.from_env()
            del os.environ["AGAMA_MEMORY_OWNER"]
            with self.assertRaises(ValueError):
                Settings.from_env()

    def test_quality_and_explicit_consent(self):
        job = AgentTask(
            b"",
            "private prompt",
            [],
            False,
            [dict(ROW, health={})],
            quality_requested=True,
        )
        job.category, job.targets, job.detailed, job.request_check = (
            "display",
            [TARGET],
            True,
            "brief_verified",
        )
        job.trace = [
            dict(
                stage="detail",
                error=None,
                unit_measurements={},
                before={},
                after={},
                commands=[],
            )
        ]
        job.stop("completed")

        def item():
            return episode(job, DEMO, "0" * 32)

        self.assertTrue(item()["eligible"])
        job.review = {
            "revision": 1,
            "measured": [],
            "advisory": [{"evidence": "unresolved"}],
        }
        self.assertFalse(item()["eligible"])
        job.review = None
        job.stop("cancelled")
        self.assertFalse(item()["eligible"])
        self.assertNotIn("private prompt", str(item()))
        for bad in (
            {},
            {"version": True, "category": "display", "recall": True, "capture": False},
            dict(version=1, category="display", recall=True, capture=1),
            dict(
                version=1,
                category="display",
                recall=True,
                capture=False,
                owner="someone",
            ),
        ):
            with self.assertRaises(ValueError):
                consent(bad)

    def test_disabled_memory_and_separate_task_namespaces(self):
        secret = "b" * 48
        cfg = replace(DEMO, pairings={hashlib.sha256(secret.encode()).hexdigest(): "second"})
        other = {"Authorization": "Bearer " + secret}
        with client(None, cfg) as api:
            spec = submit("brief", prompt="Box: part cube 1x1x1 at 0,0,0")
            key = spec["job_id"]
            api.post("/v2/tasks", json=spec).raise_for_status()
            self.assertEqual(api.get("/v2/tasks/" + key, headers=other).status_code, 404)
            self.assertEqual(api.delete("/v2/tasks/" + key, headers=other).status_code, 404)
            api.post("/v2/tasks", json=spec, headers=other).raise_for_status()
            request = dict(
                spec,
                quality=True,
                memory=dict(version=1, category="display", recall=True, capture=False),
            )
            self.assertEqual(api.post("/v2/tasks", json=request).status_code, 503)
            api.delete("/v2/tasks/" + key).raise_for_status()
            v1 = dict(job_id=key, inspection=[], mode="demo", prompt="A fixture")
            api.post("/v1/jobs", json=v1).raise_for_status()
            self.assertEqual(api.get("/v1/jobs/" + key, headers=other).status_code, 404)
            self.assertEqual(api.delete("/v1/jobs/" + key, headers=other).status_code, 404)


@unittest.skipUnless(os.getenv("AGAMA_TEST_PRIVATE_DB") == "1", "requires disposable PostgreSQL")
class DatabaseTests(unittest.TestCase):
    def test_persistent_ratings_versions_dedup_isolation_and_erasure(self):
        dsn = os.environ["AGAMA_DATABASE_URL"]
        store = Store(dsn)
        owner, other = uuid4().hex, uuid4().hex
        key = uuid4().hex
        data = dict(
            task=key,
            category="display",
            versions=versions(DEMO),
            editing=False,
            budget=None,
            strategy={"stages": [], "measured_unit_extents": {"cube": [1, 1, 1]}},
            eligible=True,
            evidence={},
        )
        store.put(owner, data)
        store.put(owner, data)
        self.assertEqual(len(store.records(owner)), 1)

        def recall(cfg=DEMO, category="display"):
            return Store(dsn).recall(owner, category, cfg, False, None)

        self.assertEqual(recall(), [])
        store.rate(owner, key, 5, 1)
        self.assertEqual(store.rate(owner, key, 5, 1), 2)
        with self.assertRaises(ValueError):
            store.rate(owner, key, 2, 1)
        self.assertEqual(len(recall()), 1)
        self.assertEqual(recall(replace(DEMO, model="changed")), [])
        self.assertEqual(recall(category="lighting"), [])
        duplicate = uuid4().hex
        store.put(owner, dict(data, task=duplicate))
        store.rate(owner, duplicate, 4, 1)
        self.assertEqual(len(recall()), 1)
        with store.transaction(owner) as conn:
            self.assertEqual(conn.execute("SELECT count(*) FROM agama_strategy").fetchone()[0], 1)
        store.rate(owner, duplicate, 2, 2)
        self.assertEqual(recall(), [])
        store.put(other, data)
        with store.transaction(other) as conn:
            self.assertEqual(
                conn.execute("SELECT DISTINCT owner FROM agama_episode").fetchall(),
                [(other,)],
            )
        secret = "b" * 48
        cfg = replace(
            DEMO,
            owner=owner,
            database_url=dsn,
            pairings={hashlib.sha256(secret.encode()).hexdigest(): other},
        )
        headers = {"Authorization": "Bearer " + secret}
        # Fresh API instance has no in-memory task or cached lookup for the saved episode.
        with client(None, cfg) as api:
            replay = submit(
                "brief",
                job_id=duplicate,
                quality=True,
                prompt="Box: part cube 1x1x1 at 0,0,0",
                memory=dict(version=1, category="display", recall=False, capture=True),
            )
            api.post("/v2/tasks", json=replay).raise_for_status()
            self.assertEqual(ready(api, "/v2/tasks/" + duplicate)["error"], "archived_task")
            path = "/v1/experience/" + duplicate
            saved = api.get(path).json()
            self.assertEqual(saved["revision"], 3)
            self.assertEqual(
                [(r["rating"], r["revision"]) for r in saved["rating_history"]], [(4, 2), (2, 3)]
            )
            self.assertEqual(api.get(path, headers=headers).status_code, 404)
            self.assertEqual(
                api.put(path + "/rating", headers=headers, json={"revision": 3, "rating": 5}).status_code,
                404,
            )
            self.assertEqual(api.delete(path, headers=headers).json()["deleted"], 0)
            self.assertEqual(api.delete("/v1/experience").json()["deleted"], 2)
            self.assertEqual(api.get("/v1/experience").json()["records"], [])
            self.assertEqual(len(api.get("/v1/experience", headers=headers).json()["records"]), 1)
            api.delete("/v1/experience", headers=headers).raise_for_status()

    def test_live_planner_receives_only_abstract_reviewed_strategy(self):
        dsn = os.environ["AGAMA_DATABASE_URL"]
        owner = uuid4().hex
        cfg = replace(
            DEMO,
            provider="compatible",
            model="test-version",
            input_rate=1,
            output_rate=1,
            database_url=dsn,
            owner=owner,
        )
        store = Store(dsn)
        key = uuid4().hex
        strategy = {
            "stages": [{"stage": "repair", "tools": ["object.transform"], "resolved": ["size_x"]}],
            "measured_unit_extents": {"cube": [1, 1, 1]},
        }
        store.put(
            owner,
            dict(
                task=key,
                category="display",
                editing=False,
                budget=None,
                versions=versions(cfg),
                strategy=strategy,
                eligible=True,
                evidence={"private": "private evidence sentinel"},
            ),
        )
        store.rate(owner, key, 5, 1)
        provider = DecisionDouble(action("blockout", CREATE, targets=[TARGET]))
        with client(provider, cfg) as api:
            item = submit(
                quality=True, memory=dict(version=1, category="display", recall=True, capture=False)
            )
            api.post("/v2/tasks", json=item).raise_for_status()
            step = ready(api, "/v2/tasks/" + item["job_id"])
            self.assertEqual(step["memory"], dict(sources=1, archived=False))
            self.assertEqual(provider.states[0]["reviewed_strategies"], [strategy])
            self.assertNotIn("private evidence sentinel", str(provider.states))
            self.assertNotIn(key, str(provider.states))
            api.delete("/v1/experience").raise_for_status()
            self.assertEqual(api.get("/v2/tasks/" + item["job_id"]).status_code, 404)
