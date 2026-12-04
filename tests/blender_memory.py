"""Paired held-out trials through the installed Blender extension and real private library."""

import importlib
import json
import os
from pathlib import Path
import time

import bpy

ui = importlib.import_module("bl_ext.user_default.agama_ai.ui")
transport = importlib.import_module("bl_ext.user_default.agama_ai.transport")
session = bpy.context.window_manager.agama_session
session.mode, session.category = "BRIEF", "display"
session.dev_pairing = True
session.token, session.port = (
    os.environ["AGAMA_TEST_PAIRING"],
    int(os.environ["AGAMA_TEST_PORT"]),
)
assert "AGAMA_DATABASE_URL" not in os.environ


def wait():
    until = time.monotonic() + 70
    while ui._pending:
        assert time.monotonic() < until
        ui.poll_result()
        time.sleep(0.025)
    assert not session.failed, (session.status, session.detail)


def create(brief, recall, visual=False):
    session.prompt, session.capture, session.recall = brief, True, recall
    session.visual, session.review_stage = visual, "detail"
    assert bpy.ops.agama.request_plan() == {"FINISHED"}, session.detail
    job = ui._pending
    wait()
    assert session.memory_key == job.job_id
    record = transport.exchange(session.port, session.token, "GET", "/v1/experience/" + job.job_id)
    audit = record["evidence"]
    assert record["eligible"] and audit["status"] == "completed" and not audit["residuals"]
    assert audit["trace"] and audit["usage"]["calls"] == job.usage["calls"]
    assert ui.ac.deviations(job.targets, job.observation) == []
    return record


seed = create(
    "Plinth: slab cube 0.88x0.53x0.127 at 0,0,0.064; post cylinder 0.12x0.12x0.37 at 0,0,0.312",
    False,
    True,
)
assert seed["rating"] is None and seed["evidence"]["visual"] is not None
assert set(seed["strategy"]["measured_unit_extents"]) == {"cube", "cylinder"}
assert any(s["stage"] == "repair" and s["resolved"] for s in seed["strategy"]["stages"])
session.rating = 5
assert bpy.ops.agama.rate_experience() == {"FINISHED"}
wait()
report = []
for name, brief in (
    (
        "instrument stand",
        "Dial stand: foot cylinder 0.56x0.56x0.13 at 0,0,0.065; mast cube 0.12x0.15x0.62 at 0,0,0.44; housing cube 0.42x0.18x0.36 at 0,0,0.92",
    ),
    (
        "display shelf",
        "Shelf: deck cube 1.24x0.42x0.135 at 0,0,0.8; west cube 0.12x0.35x0.74 at -0.5,0,0.37; east cube 0.12x0.35x0.74 at 0.5,0,0.37 mirror west",
    ),
):
    if report:
        with_memory, baseline = create(brief, True), create(brief, False)
    else:
        baseline, with_memory = create(brief, False), create(brief, True)
    a, b = baseline["evidence"], with_memory["evidence"]
    assert a["retrieved"] == [] and b["retrieved"] == [seed["task"]]
    assert a["targets"] == b["targets"] and a["residuals"] == b["residuals"] == {}
    assert a["usage"]["calls"] > b["usage"]["calls"] and len(a["trace"]) > len(b["trace"])
    report.append(
        {
            "subject": name,
            "baseline": a["usage"],
            "memory": b["usage"],
            "batches": [len(a["trace"]), len(b["trace"])],
            "open_checks": [0, 0],
        }
    )
# A different category has no approved strategy. Recall alone must not change the planner.
session.category = "lighting"
control = create(brief, True)["evidence"]
assert control["retrieved"] == [] and control["usage"]["calls"] == report[-1]["baseline"]["calls"]
Path("memory-comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print("POSTGRES BLENDER MEMORY PASSED", report, flush=True)
