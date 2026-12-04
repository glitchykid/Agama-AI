"""Supervised, time-bounded model comparison on an already allocated worker."""

import json
import os
import secrets
from pathlib import Path
import subprocess
import sys
import time
from uuid import uuid4

from . import dataset as ds, evaluation as ev, model as ml, registry, replay


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    content = ds.packed(value) + b"\n"
    tmp = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    tmp.write_bytes(content)
    os.replace(tmp, path)


def implementation():
    return ds.digest(
        {
            "code": {
                p.name: p.read_text(encoding="utf-8") for p in sorted(Path(__file__).parent.glob("*.py"))
            },
            "regressions": ds.regression_cases(),
        }
    )


def snapshot(work, data):
    path = work / "datasets" / (data["id"] + ".json")
    save(path, {k: v for k, v in data.items() if k != "filter_counts"})
    return path


def budget(order, data):
    ds.require(
        order["approved"] is True
        and order["dataset"] == data["id"]
        and order["model"] == "Qwen/Qwen2.5-0.5B-Instruct"
        and order["model_license"] == "Apache-2.0",
        "Expected approval for the exact dataset and reviewed base model",
    )
    ds.hash_id(order["base_digest"])
    ds.hash_id(order["allocation_id"])
    ds.require(
        order["device"] in ("cpu", "cuda") and order["environment"] in ("local", "allocated"),
        "Unsupported worker configuration",
    )
    seconds, rate, cap = (order[k] for k in ("wall_seconds", "hourly_usd_cents", "max_usd_cents"))
    ds.require(
        all(type(v) is int for v in (seconds, rate, cap))
        and 1 <= seconds <= 86400
        and 0 <= rate <= 100000
        and 0 <= cap <= 100000
        and (rate * seconds + 3599) // 3600 <= cap,
        "Allocation exceeds approved cost",
    )
    if order["environment"] == "local":
        ds.require(rate == cap == 0, "Local experiment uses zero provider charges")
    else:
        ds.require(
            rate > 0 and order["external_shutdown_confirmed"] is True and order["cloud_data_cleared"] is True,
            "Allocated workers require approved data locality and an external spending stop",
        )
    return seconds


def start(work, vault, base, order_file):
    data = ds.build(vault)
    snapshot(work, data)
    if not ds.ready(data):
        return {
            "status": "insufficient_data",
            "dataset": data["id"],
            "inventory": ds.inventory(data),
            "charge_cents": 0,
        }
    fresh = registry.fresh_test(work, data["splits"]["test"])
    if len({r["family"] for r in fresh}) < 16:
        return {"status": "fresh_holdout_needed", "dataset": data["id"], "charge_cents": 0}
    val, train = (data["splits"][name] for name in ("validation", "train"))
    controls = ev.controls(val, train)
    if not ev.need(controls):
        return {
            "status": "non_weight_controls_sufficient",
            "dataset": data["id"],
            "validation": controls,
            "charge_cents": 0,
        }
    ds.require(base and order_file, "A reviewed local base and training order are required")
    order_bytes = ds.read(order_file, 32768)
    order = json.loads(order_bytes)
    seconds = budget(order, data)
    run = uuid4().hex
    ticket = secrets.token_hex(32)
    dest = work / "runs" / run
    # Each approval authorizes one allocation, including failed and interrupted runs.
    with registry.transaction(work) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS allocations (approval TEXT PRIMARY KEY, run TEXT UNIQUE NOT NULL, ticket TEXT)"
        )
        db.execute("INSERT INTO allocations VALUES (?,?,?)", (order["allocation_id"], run, ds.digest(ticket)))
        dest.mkdir(parents=True)
        save(dest / "order.json", order)
    started = time.monotonic()
    status = "interrupted"
    try:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "research.tuning.experiment",
                str(work.resolve()),
                str(base.resolve()),
                run,
            ],
            cwd=Path(__file__).resolve().parents[2],
            check=True,
            timeout=seconds,
            input=ticket.encode("ascii"),
            env=os.environ
            | {"HF_HUB_OFFLINE": "1", "HF_HUB_DISABLE_TELEMETRY": "1", "TOKENIZERS_PARALLELISM": "false"},
        )
        report = json.loads(ds.read(dest / "report.json", 16_000_000))
        ds.require(ds.build(vault)["id"] == data["id"], "Training authorization changed during experiment")
        status = report["status"]
        key = None
        if (dest / "adapter").is_dir():
            adapter_digest = ml.fingerprint(dest / "adapter", True)
            if report.get("frozen_adapter"):
                ds.require(
                    report["frozen_adapter"] == adapter_digest, "Frozen model changed after evaluation"
                )
            manifest = dict(
                run=run,
                dataset=data["id"],
                base=order["base_digest"],
                report=ds.digest(report),
                adapter=adapter_digest,
                qualified=status == "qualified_for_shadow_review",
                implementation=implementation(),
                params=ml.PARAMS,
                worksheet=report.get("worksheet"),
            )
            key = registry.register(work, manifest)
        return {"status": status, "model_version": key, "run": run, "report": str(dest / "report.json")}
    except subprocess.TimeoutExpired:
        status = "deadline_exceeded"
        raise ValueError("Training worker stopped at its approved time limit") from None
    finally:
        elapsed = time.monotonic() - started
        save(
            dest / "usage.json",
            dict(
                status=status,
                elapsed_seconds=elapsed,
                hourly_usd_cents=order["hourly_usd_cents"],
                estimated_usd_cents=elapsed * order["hourly_usd_cents"] / 3600,
                max_usd_cents=order["max_usd_cents"],
            ),
        )


def worker(work, base, run):
    ticket = sys.stdin.buffer.read(65).decode("ascii")
    ds.hash_id(ticket)
    with registry.transaction(work) as db:
        claimed = db.execute(
            "UPDATE allocations SET ticket=NULL WHERE run=? AND ticket=?", (run, ds.digest(ticket))
        ).rowcount
        ds.require(claimed == 1, "Worker requires an unused supervisor allocation")
    dest = work / "runs" / run
    order = json.loads(ds.read(dest / "order.json", 32768))
    key = ds.hash_id(order["dataset"])
    data = ds.load_snapshot(work, key)
    ds.require(ds.ready(data), "Insufficient dataset")
    budget(order, data)
    ds.require(
        ds.read(base / "LICENSE", 131072).find(b"Apache License") >= 0
        and ml.fingerprint(base) == order["base_digest"],
        "Base snapshot differs from reviewed approval",
    )
    net, tok = ml.load_base(base, order["device"])
    train, validation, test = (data["splits"][s] for s in ds.SPLITS)

    test = registry.fresh_test(work, test)
    ds.require(len({r["family"] for r in test}) >= 16, "Fresh independent holdout exhausted")

    def predictions(net, rows, assisted=True):
        return [ml.predict(net, tok, r["input"], train, assisted) for r in rows]

    def measure(net, rows, assisted=True):
        return ev.score(rows, predictions(net, rows, assisted))

    def baselines(rows):
        return dict(
            ev.controls(rows, train), base_prompt=measure(net, rows, False), base_assisted=measure(net, rows)
        )

    measured = baselines(validation)
    report = dict(
        dataset=key,
        base=order["base_digest"],
        params=ml.PARAMS,
        environment=ml.environment(),
        implementation=implementation(),
        validation_controls=measured,
        status="base_sufficient",
    )
    if ev.need(measured):
        tuned, training = ml.fit(net, tok, train, dest / "adapter")
        candidate = measure(tuned, validation)
        report.update(training=training, validation_candidate=candidate, status="validation_rejected")
        regressions = ds.regression_cases()
        predictions_on_controls = predictions(tuned, regressions)
        report["legacy_regressions"] = {
            r["fixture"]: p == r["answer"] for r, p in zip(regressions, predictions_on_controls)
        }
        if (
            all(report["legacy_regressions"].values())
            and not candidate["invalid"]
            and all(candidate["accuracy"] >= b["accuracy"] + 0.05 for b in measured.values())
        ):
            # Freeze weights and reserve test families before accessing any test labels.
            report["frozen_adapter"] = ml.fingerprint(dest / "adapter", True)
            registry.claim_test(work, {"splits": {"test": test}}, run)
            strongest = max(measured, key=lambda k: measured[k]["accuracy"])
            with tuned.disable_adapter():
                answers = {
                    "rules": [ev.rule(r["input"]) for r in test],
                    "retrieval": [ev.neighbor(r["input"], train) for r in test],
                    "base_prompt": predictions(net, test, False),
                    "base_assisted": predictions(net, test),
                }
                controls = {k: ev.score(test, v) for k, v in answers.items()}
            predicted = predictions(tuned, test)
            candidate = ev.score(test, predicted)
            sheet, blind_key = replay.pairs(test, answers[strongest], predicted, run)
            save(dest / "replay-pairs.json", sheet)
            save(dest / "replay-key.json", blind_key)
            report.update(worksheet=ds.digest([sheet, blind_key]), replay_control=strongest)
            comparison = ev.compare(candidate, controls)
            report.update(
                test_candidate=candidate,
                test_controls=controls,
                comparison=comparison,
                status="qualified_for_shadow_review"
                if all(r["passed"] for r in comparison.values())
                else "test_rejected",
            )
    save(dest / "report.json", report)


if __name__ == "__main__":
    worker(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3])
