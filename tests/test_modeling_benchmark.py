"""Audit the evidence boundaries without invoking or impersonating a live model."""

from collections import Counter
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from research.modeling import catalog, report, runner


class ProfessionalBenchmarkTests(unittest.TestCase):
    def test_catalog_freeze(self):
        cases = list(catalog.CASES.values())
        self.assertEqual(
            Counter(c["level"] for c in cases), {1: 3, 2: 4, 3: 4, 4: 4, 5: 2}
        )
        self.assertEqual(len({c["prompt"] for c in cases}), 17)
        for case in cases:
            self.assertLessEqual(len(case["prompt"]), 512)
            self.assertGreater(case["extent"], 0)
            self.assertGreaterEqual(
                min(len(case[k]) for k in ("objective", "artistic")), 2
            )
        self.assertEqual(
            catalog.SUITE,
            "71a99ecf4fe647914763575ca38b23fad158b656d1f4de6b937ff53b9cd7060c",
        )

    def test_no_demo_no_private_db_no_unpriced_host(self):
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            runner.preflight(0.1, False)
        env = {
            "AGAMA_PROVIDER": "compatible",
            "AGAMA_MODEL": "integration-test",
            "AGAMA_PROVIDER_KEY": "test-value",
            "AGAMA_BASE_URL": "https://example.invalid/v1",
            "AGAMA_DATABASE_URL": "unrelated",
            "AGAMA_INPUT_USD_PER_M": "0",
            "AGAMA_OUTPUT_USD_PER_M": "1",
        }
        with patch.dict(os.environ, env, clear=True):
            with self.assertRaises(ValueError):
                runner.preflight(0.02, False)
            os.environ["AGAMA_INPUT_USD_PER_M"] = "1"
            for cap in (float("nan"), float("inf"), 0, -1, 0.201):
                with self.assertRaises(ValueError):
                    runner.preflight(cap, False)
            self.assertEqual(runner.preflight(0.1, False)[0].database_url, "")
            with self.assertRaises(ValueError):
                runner.preflight(0.1, True)
            os.environ["AGAMA_BASE_URL"] = "http://127.0.0.1:5000/v1"
            self.assertEqual(runner.preflight(0, False)[0].provider, "compatible")

    def test_meter_tracks_retry_and_unknown_usage(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "events"
            rows = [
                {"event": "call"},
                {"event": "http_attempt"},
                {"event": "http_attempt"},
                {
                    "event": "reply",
                    "kind": "plan",
                    "model": "test-only",
                    "input_tokens": 10,
                    "output_tokens": 2,
                },
                {"event": "validation_error"},
            ]
            cfg = SimpleNamespace(input_rate=1, output_rate=2)
            path.write_text("\n".join(map(json.dumps, rows)))
            meter = runner.summarize(path, cfg)
            self.assertEqual(
                (meter["calls"], meter["http_attempts"], meter["validation_errors"]),
                (1, 2, 1),
            )
            self.assertEqual(meter["estimated_usd"], 0.000014)
            with path.open("a") as out:
                out.write('\n{"event":"call"}\n{"event":"interrupted"}')
            self.assertIsNone(runner.summarize(path, cfg)["estimated_usd"])
            self.assertIsNone(meter["actual_usd"])

    def test_independent_review_and_integrity(self):
        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            self.assertEqual(
                report.html(base).read_text(encoding="utf-8").count("<p>Not run.</p>"),
                17,
            )
            folder = base / "runs" / ("a" * 32)
            folder.mkdir(parents=True)
            for name in runner.FILES:
                (folder / name).write_bytes(b"test bytes")
            runner.write(folder / "technical.json", {"triangles": 12})
            r = dict(
                run=folder.name,
                case="mug",
                suite=catalog.SUITE,
                configured_model="<unsafe>",
                status="incomplete",
                vision=False,
                memory=False,
                repair=False,
                meter={"reported_models": []},
                artifacts={name: runner.digest(folder / name) for name in runner.FILES},
            )
            runner.write(folder / "run.json", r)
            response = report.form(folder)
            with self.assertRaises(ValueError):
                report.validate_review(response, response)
            response.update(
                independent=True, reviewer="Artist A", summary="<independent notes>"
            )
            response["scores"] = dict.fromkeys(catalog.ART, 3)
            for item in response["observations"].values():
                item.update(verdict="uncertain", evidence="Test inspection")
            file = base / "assessment.json"
            runner.write(file, response)
            report.review(folder, file)
            page = report.html(base).read_text(encoding="utf-8")
            self.assertIn("&lt;independent notes&gt;", page)
            self.assertNotIn("<unsafe>", page)
            self.assertEqual(page.count("<img "), 6)
            report.reconcile(folder, 0.001, file)
            with self.assertRaises(FileExistsError):
                report.reconcile(folder, 0.002, file)
            (folder / "asset.blend").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                report.review(folder, file)
            self.assertNotIn("<img ", report.html(base).read_text(encoding="utf-8"))

    def test_only_single_factor_pairs(self):
        a = dict(
            case="mug",
            suite=catalog.SUITE,
            package_sha256="x",
            source="a",
            blender="b",
            cap_usd=0.1,
            category="vessel",
            provider="compatible",
            configured_model="test",
            endpoint_sha256="local",
            meter={"reported_models": ["m"]},
            input_rate=0,
            output_rate=0,
            vision=False,
            memory=False,
            repair=True,
        )
        self.assertEqual(report.comparison(a, a | {"vision": True}), "vision")
        for changes in (
            {},
            {"vision": True, "memory": True},
            {"source": "z", "vision": True},
        ):
            self.assertIsNone(report.comparison(a, a | changes))
