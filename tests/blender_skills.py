"""Compose two independently discovered and published skills on an unseen assembly."""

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
session.prompt = (
    "Gauge pedestal: drum cylinder 0.65x0.65x0.24 at 0,0,0.12; bracket cube 0.26x0.19x0.57 at 0,0,0.525"
)
session.capture, session.recall = True, True
assert bpy.ops.agama.request_plan() == {"FINISHED"}
job = ui._pending
until = time.monotonic() + 70
while ui._pending:
    assert time.monotonic() < until
    ui.poll_result()
    time.sleep(0.025)
assert not session.failed, (session.status, session.detail)
saved = transport.exchange(session.port, session.token, "GET", "/v1/experience/" + job.job_id)
audit = saved["evidence"]
applied = audit["skill_applications"]
assert saved["eligible"] and not audit["residuals"] and not ui.ac.deviations(job.targets, job.observation)
assert len({row["skill"] for row in applied}) == 2 and {row["part"] for row in applied} == {
    "drum",
    "bracket",
}
assert all(row["revision"] == 1 for row in applied)
assert {row["primitive_profile"] for row in job.observation} == {"cube", "cylinder"}
assert all(cmd["tool"] != "skill.apply" for step in audit["trace"] for cmd in step["commands"])
Path("skill-assembly.json").write_text(
    json.dumps(
        {
            "applied": applied,
            "measurements": job.observation,
            "residuals": audit["residuals"],
        },
        indent=2,
    ),
    encoding="utf-8",
)
print("HELD-OUT BLENDER SKILL COMPOSITION PASSED", applied)
