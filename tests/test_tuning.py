"""Research lab boundary tests. All evidence, reviews and candidate files here are test fixtures."""

from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from contracts.v2 import quality
from research.tuning import dataset as ds, evaluation as ev, experiment, intake, model, registry, replay


def blob(root, folder, data):
    path = root / folder
    path.mkdir(exist_ok=True)
    key = hashlib.sha256(data).hexdigest()
    (path / key).write_bytes(data)
    return key


def fixture():
    name = "confidential"
    target = dict(id=name, size=[1, 1, 1], center=[0, 0, 0], mirror_of=None)
    row = dict(
        target,
        location=[0] * 3,
        scale=[1] * 3,
        rotation=[0] * 3,
        kind="MESH",
        triangles=12,
        modified=False,
        base_vertices=8,
        base_faces=6,
        face_normals=[[1, 0, 0]] * 6,
        mirror_matches=[],
        contacts=[],
        unchecked_contacts=[],
        health=dict.fromkeys(quality.HEALTH, 0),
    )
    del row["mirror_of"]
    step = dict(
        stage="repair",
        error=None,
        before={name + "/loose_vertices": 1},
        after={},
        commands=[dict(tool="mesh.clean", args={"object": name})],
    )
    detail = dict(
        step, stage="detail", before={}, commands=[dict(tool="object.measure", args={"object": name})]
    )
    return dict(
        task="a" * 32,
        category="display",
        eligible=True,
        rating=5,
        budget=None,
        versions=dict(tools=ds.TOOL_VERSION, contract=2),
        skill_consent=True,
        evidence=dict(
            status="completed",
            error=None,
            targets=[target],
            final_measurements=[row],
            visual=None,
            front_iou=None,
            residuals={},
            request_check="brief_verified",
            planner_history=["private@example.invalid"],
            trace=[step, detail],
        ),
    )


def grant(root, item, family):
    source = blob(root, "exports", ds.packed(item))
    proof = dict(
        source=source,
        family=family,
        license="project-owned",
        origin="project",
        purpose="repair-policy-training-v1",
        training_rights_verified=True,
        human_reviewed=True,
        independent_blender_replay=True,
        separate_opt_in=True,
        rights_receipt=blob(root, "receipts", b"rights fixture"),
        replay_receipt=blob(root, "receipts", b"review fixture"),
    )
    return dict(
        source=source,
        family=family,
        license=proof["license"],
        origin=proof["origin"],
        training=True,
        reviewed=True,
        withdrawn=False,
        approval=blob(root, "approvals", ds.packed(proof)),
    )


class DataTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.item = fixture()
        self.grant = grant(self.root, self.item, ds.digest("family"))

    def build(self, *rows):
        (self.root / "grants.json").write_bytes(ds.packed(dict(version=1, grants=rows)))
        return ds.build(self.root)

    def test_export_projection_and_rights(self):
        data = self.build(self.grant)
        self.assertEqual(data, self.build(self.grant))
        (row,) = [r for split in data["splits"].values() for r in split]
        self.assertEqual(row["answer"], ["mesh.clean"])
        self.assertNotIn("confidential", str(data))
        self.assertNotIn("@", str(data))
        for change in (
            dict(training=False),
            dict(withdrawn=True),
            dict(license="unknown"),
            dict(reviewed=False),
        ):
            self.assertFalse(self.build(dict(self.grant, **change))["provenance"])
        with self.assertRaises(ValueError):
            self.build(self.grant, self.grant)
        with self.assertRaises(ValueError):
            self.build(dict(self.grant, family=ds.digest("other")))
        (self.root / "exports" / self.grant["source"]).write_text("{}")
        with self.assertRaises(ValueError):
            self.build(self.grant)

    def test_intake_requires_bound_evidence_and_never_grants_itself(self):
        root = self.root
        approved = root / "approvals" / self.grant["approval"]
        proof = json.loads(approved.read_bytes())
        vault = root / "other"
        args = (
            vault,
            root / "exports" / proof["source"],
            approved,
            root / "receipts" / proof["rights_receipt"],
            root / "receipts" / proof["replay_receipt"],
        )
        self.assertEqual(intake.stage(*args), self.grant)
        self.assertFalse((vault / "grants.json").exists())
        with self.assertRaises(ValueError):
            intake.stage(*args[:-1], args[-2])

    def test_dedup_conflict_and_family_isolation(self):
        item = deepcopy(self.item)
        item["task"] = "b" * 32
        family = self.grant["family"]
        second = grant(self.root, item, family)
        self.assertEqual(self.build(self.grant, second)["filter_counts"]["duplicates"], 1)
        other = next(ds.digest(i) for i in range(100) if ds.split_for(ds.digest(i)) != ds.split_for(family))
        data = self.build(self.grant, grant(self.root, item, other))
        self.assertEqual(data["filter_counts"]["ambiguous_or_cross_split"], 2)
        item["evidence"]["trace"][0]["commands"] *= 2
        data = self.build(self.grant, grant(self.root, item, family))
        self.assertEqual(data["filter_counts"]["ambiguous_or_cross_split"], 2)

    def test_bad_quality_and_failed_commands_excluded(self):
        for change in (
            lambda r: r.update(rating=2),
            lambda r: r["evidence"].update(status="cancelled"),
            lambda r: r["evidence"].update(visual={"advisory": ["failed"]}),
            lambda r: r["evidence"]["trace"][0].update(error="rejected"),
            lambda r: r["evidence"]["trace"][0].update(after={"confidential/loose_vertices": 2}),
            lambda r: r["evidence"]["trace"][0]["commands"][0].update(tool="unknown"),
            lambda r: r["evidence"]["final_measurements"][0].update(size=[2, 1, 1]),
        ):
            item = deepcopy(self.item)
            change(item)
            self.assertFalse(self.build(grant(self.root, item, self.grant["family"]))["provenance"])

    def test_empty_preflight_skips_model_and_worker(self):
        self.build()
        with patch.object(experiment.subprocess, "run", side_effect=AssertionError):
            result = experiment.start(self.root / "work", self.root, None, None)
            self.assertEqual(result["status"], "insufficient_data")
            self.assertEqual(result["charge_cents"], 0)


class ProtocolTests(unittest.TestCase):
    def test_cost_and_conservative_family_gate(self):
        data = {"id": ds.digest("data")}
        order = dict(
            dataset=data["id"],
            approved=True,
            base_digest=ds.digest("base"),
            model="Qwen/Qwen2.5-0.5B-Instruct",
            model_license="Apache-2.0",
            environment="allocated",
            device="cpu",
            wall_seconds=3600,
            hourly_usd_cents=2,
            max_usd_cents=2,
            allocation_id=ds.digest("order"),
            external_shutdown_confirmed=True,
            cloud_data_cleared=True,
        )
        self.assertEqual(experiment.budget(order, data), 3600)
        for change in (
            dict(max_usd_cents=1),
            dict(wall_seconds=-1),
            dict(approved=False),
            dict(external_shutdown_confirmed=False),
        ):
            with self.assertRaises(ValueError):
                experiment.budget(dict(order, **change), data)
        rows = [dict(family=str(i), input={"category": "display"}, answer=["mesh.clean"]) for i in range(16)]
        yes, no = ["mesh.clean"], ["object.measure"]
        candidate = ev.score(rows, [yes] * 16)
        self.assertTrue(
            ev.compare(candidate, {"base": ev.score(rows, [no] * 8 + [yes] * 8)})["base"]["passed"]
        )
        self.assertFalse(
            ev.compare(candidate, {"base": ev.score(rows, [no] * 2 + [yes] * 14)})["base"]["passed"]
        )
        self.assertFalse(
            ev.compare(ev.score(rows, [None] + [yes] * 15), {"base": ev.score(rows, [no] * 16)})["base"][
                "passed"
            ]
        )

    def test_deadline_consumes_one_allocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            rows = [
                {
                    "family": ds.digest(i),
                    "id": ds.digest(i),
                    "input": ds.features("display", {"p/symmetry": 1}, []),
                    "answer": ["mesh.clean"],
                }
                for i in range(48)
            ]
            data = {
                "id": ds.digest("fixture"),
                "splits": {"train": rows[:24], "validation": rows[24:32], "test": rows[32:]},
            }
            # Override only the scores of the non-neural controls to exercise admission at the timeout boundary.
            order = dict(
                approved=True,
                model="Qwen/Qwen2.5-0.5B-Instruct",
                model_license="Apache-2.0",
                device="cpu",
                environment="local",
                hourly_usd_cents=0,
                max_usd_cents=0,
                wall_seconds=1,
                dataset=data["id"],
                base_digest=ds.digest("base"),
                allocation_id=ds.digest("allocation"),
            )
            path = work / "order.json"
            experiment.save(path, order)
            with (
                patch.object(ds, "build", return_value=data),
                patch.object(ev, "need", return_value=True),
                patch.object(
                    subprocess, "run", side_effect=subprocess.TimeoutExpired("worker", 1)
                ) as launched,
            ):
                with self.assertRaisesRegex(ValueError, "time limit"):
                    experiment.start(work, work, work, path)
                with self.assertRaises(sqlite3.IntegrityError):
                    experiment.start(work, work, work, path)
                self.assertEqual(launched.call_count, 1)
            self.assertIn("deadline_exceeded", next(work.glob("runs/*/usage.json")).read_text())

    def test_heldout_once_and_shadow_rollout(self):
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            data = {
                "id": ds.digest("dataset"),
                "splits": {"test": [dict(id=ds.digest(i), family=ds.digest(i)) for i in range(16)]},
            }
            registry.claim_test(work, data, "one")
            with self.assertRaises(sqlite3.IntegrityError):
                registry.claim_test(work, data, "two")
            sheet, key = replay.pairs(
                data["splits"]["test"], [["object.measure"]] * 16, [["mesh.clean"]] * 16, "fixture"
            )
            dest = work / "runs" / "fixture"
            adapter = dest / "adapter"
            adapter.mkdir(parents=True)
            for file in model.ADAPTER_FILES:
                (adapter / file).write_bytes(b"test only")
            experiment.save(dest / "replay-pairs.json", sheet)
            experiment.save(dest / "replay-key.json", key)
            m = dict(
                dataset=data["id"],
                run="fixture",
                adapter=model.fingerprint(adapter, True),
                worksheet=ds.digest([sheet, key]),
                qualified=True,
            )
            version = registry.register(work, m)
            self.assertIsNone(registry.resolve(work, data)[0])
            results = []
            for case in sheet:
                c = key[case["id"]]
                trial = {s: dict(open_checks=0, accepted=True, calls=2 if c == s else 3) for s in ("A", "B")}
                receipt = blob(
                    work,
                    "receipts",
                    ds.packed(
                        dict(
                            case=ds.digest(case),
                            **trial,
                            matched_scene_and_budget=True,
                            independent_review=True,
                        )
                    ),
                )
                results.append(dict(id=case["id"], **trial, receipt=receipt))
            digest = ds.digest(results)
            (work / digest).write_bytes(ds.packed(results))
            approval = work / "approval.json"
            experiment.save(
                approval,
                dict(
                    model=version,
                    dataset=data["id"],
                    target="private-shadow",
                    operator_approved=True,
                    independent_regression_review=True,
                    results_digest=digest,
                ),
            )
            registry.promote(work, version, data, approval)
            self.assertEqual(registry.resolve(work, data)[0], m)
            with self.assertRaises(ValueError):
                registry.resolve(work, {"id": ds.digest("revoked")})
            second = registry.register(work, dict(m, run_label="second test version"))
            packet = json.loads(approval.read_bytes())
            experiment.save(approval, dict(packet, model=second))
            registry.promote(work, second, data, approval)
            self.assertEqual(registry.rollback(work, data), version)
            (adapter / "adapter_config.json").write_text("altered")
            with self.assertRaises(ValueError):
                registry.resolve(work, data)
            self.assertIsNone(registry.rollback(work, data))
            with self.assertRaises(ValueError):
                replay.verify(sheet, key, results[1:], work / "receipts")
