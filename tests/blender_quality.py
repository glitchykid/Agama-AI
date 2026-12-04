"""Run damaged, editable assets through the installed UI and real paired service."""

import base64
import importlib
import json
import os
from pathlib import Path
import sys
import time
from uuid import uuid4

import bmesh
import bpy

PREFIX = "bl_ext.user_default.agama_ai."
ui = importlib.import_module(PREFIX + "ui")
engine = importlib.import_module(PREFIX + "agent_engine")
modeling = importlib.import_module(PREFIX + "modeling")
raster = importlib.import_module(PREFIX + "raster")
session = bpy.context.window_manager.agama_session
session.mode, session.refine = "BRIEF", True
session.dev_pairing = True
session.token, session.port = os.environ["AGAMA_TEST_PAIRING"], int(os.environ["AGAMA_TEST_PORT"])
ctx = bpy.context
sentinel = ctx.active_object
sentinel_data = sentinel.data
cases = json.loads((Path(__file__).parent / "fixtures/repair_cases.json").read_text())


def fixture(parts):
    job = modeling.Job(uuid4().hex)
    for name, pos, scale in parts:
        modeling.primitive_create(job, name, "cube")
        modeling.transform(job, name, pos, [0, 0, 0], scale)
    ctx.scene.collection.children.link(job.root)
    ctx.view_layer.update()
    ctx.view_layer.objects.active = next(iter(job.objects.values()))
    return job


def run(prompt):
    session.prompt = prompt
    assert bpy.ops.agama.request_plan() == {"FINISHED"}, session.detail
    deadline = time.monotonic() + 70
    while ui._pending and time.monotonic() < deadline:
        ui.poll_result()
        time.sleep(0.025)
    assert ui._pending is None
    return json.loads(session.quality_json)


research_probes = []


def probe(name, report):
    first = report["checkpoints"][0]
    research_probes.append({"fixture":name,"before":first["before"],
                            "sequence":[cmd["tool"] for cmd in first["commands"]],
                            "remaining":len(report["remaining"]),"repairs":report["assessment"]["repairs"]})


for case in cases:
    job = fixture(case["parts"])
    if case["damage"] == "topology":
        mesh = job.objects["base"].data
        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            bm.faces.ensure_lookup_table()
            bm.faces[0].normal_flip()
            bm.verts.new((0.1, 0.1, 0.1))
            bm.faces.new([bm.verts.new((x, 0, 0)) for x in (-0.2, 0, 0.2)])
            bm.to_mesh(mesh)
        finally:
            bm.free()
        mesh.update()
    elif case["damage"] == "corner":
        mesh = job.objects["right"].data
        mesh.vertices[0].co.z *= 0.65
        mesh.update()
    ctx.view_layer.update()
    originals = dict(job.objects)
    left_mesh = originals["left"].data if "left" in originals else None
    report = run(case["brief"])
    assert report["status"] == "completed" and not report["remaining"], (session.detail, report)
    probe(case["case"], report)
    checkpoints = report["checkpoints"]
    before = checkpoints[0]["before"]
    assert set(case["expected"]) <= before.keys(), (case, before)
    assert 0 < report["assessment"]["repairs"] <= 3
    assert all(r["accepted"] for r in checkpoints)
    owned = engine.owned(ctx.scene, job.root)
    assert all(owned[k] == obj for k, obj in originals.items())
    if left_mesh:
        assert owned["left"].data == left_mesh and not owned["left"].modifiers
    assert sentinel.data == sentinel_data
    print(
        "QUALITY FIXTURE",
        case["case"],
        len(before),
        "->",
        len(report["remaining"]),
        [[cmd["tool"] for cmd in r["commands"]] for r in checkpoints],
        flush=True,
    )

# The reference deliberately conflicts with the target width. Reject the geometry improvement.
job = fixture([["body", [0, 0, 0], [1, 1, 2]]])
raw = base64.b64decode(raster.render(ui.snapshot(ctx, job.id))["front_clay"])
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
png = importlib.import_module("backend.vision").png

reference = Path("tall-reference.png").resolve()
reference.write_bytes(png(raw))
session.visual, session.aligned, session.reference_path = True, True, str(reference)
rows, stamp = engine.inspect_asset(ctx, job.id)
report = run("Resize body to 1x1x1")
assert session.failed and report["status"] == "no_progress", report
failed = report["checkpoints"][0]
assert not failed["accepted"] and failed["before"] and not failed["candidate"]
assert failed["visual_after"]["front_iou"] < failed["visual_before"]["front_iou"]
assert engine.inspect_asset(ctx, job.id) == (rows, stamp)
assert "agama_checkpoint" not in job.root
print("QUALITY ROLLBACK", failed["visual_before"], failed["visual_after"], report["status"], flush=True)

# A cube of the right size is insufficient evidence for a cylindrical part.
job = fixture([["body", [0, 0, 0], [1, 1, 1]]])
rows, stamp = engine.inspect_asset(ctx, job.id)
report = run("Dial: body cylinder 1x1x1 at 0,0,0")
assert report["status"] == "needs_review" and report["assessment"]["request_check"] == "uncertain", report
assert report["remaining"] == {"body/base_shape": 1}
assert engine.inspect_asset(ctx, job.id) == (rows, stamp)

# A smaller closed shell entirely within another part has no crossing triangles.
job = fixture([["case", [0, 0, 0], [2, 2, 2]], ["peg", [0, 0, 0], [0.5, 0.5, 0.5]]])
rows, _ = engine.inspect_asset(ctx, job.id)
assert {r["id"]: r["contacts"] for r in rows} == {"case": ["peg"], "peg": ["case"]}

# One corrected dimension cannot compensate for a newly misplaced part.
job = fixture([["base", [0, 0, 0], [1, 1, 2]], ["cap", [2, 0, 0], [1, 1, 1]]])
rows, stamp = engine.inspect_asset(ctx, job.id)
targets = [{"id": r["id"], "center": r["center"], "size": [1, 1, 1], "mirror_of": None} for r in rows]
commands = [
    {
        "tool": "object.transform",
        "args": {"object": key, "location": loc, "scale": [1] * 3, "rotation_deg": [0] * 3},
    }
    for key, loc in (("base", [0, 0, 0]), ("cap", [2.4, 0, 0]))
]
decision = {
    "stage": "repair",
    "reason": "Test a mixed outcome",
    "targets": targets,
    "steps": [{"stage": "repair", "parts": ["base", "cap"], "goal": "Fit the volumes"}],
    "commands": commands,
}
audit = {}
restored, restored_stamp, error = engine.apply_batch(
    ctx, job.id, uuid4().hex, 1, decision, stamp, targets=targets, audit=audit
)
assert error and "cap/center_x" in error and rows == restored and stamp == restored_stamp
assert audit["retained"] == audit["before"] and "base/size_z" not in audit["candidate"]
# A dimension improvement that distorts a required primitive must restore the original mesh data.
job = fixture([["body", [0, 0, 0], [1, 1, 2]]])
rows, stamp = engine.inspect_asset(ctx, job.id)
original_mesh = job.objects["body"].data
targets = [{"id": "body", "size": [1, 1, 1], "center": [0, 0, 0], "mirror_of": None, "base_shape": "cube"}]
decision = {
    "stage": "repair",
    "reason": "Fit the body",
    "targets": targets,
    "steps": [{"stage": "repair", "parts": ["body"], "goal": "Fit the body"}],
    "commands": [
        {
            "tool": "object.transform",
            "args": {"object": "body", "location": [0] * 3, "rotation_deg": [0] * 3, "scale": [1] * 3},
        },
        {"tool": "mesh.offset_vertex", "args": {"object": "body", "vertex": 0, "offset": [0.05, 0, 0]}},
    ],
}
restored, restored_stamp, error = engine.apply_batch(
    ctx, job.id, uuid4().hex, 1, decision, stamp, targets=targets
)
assert error and "base_shape" in error and (restored, restored_stamp) == (rows, stamp)
assert job.objects["body"].data == original_mesh
job = fixture([["body",[0,0,0],[1,1,1]]])
mesh = job.objects["body"].data
bm = bmesh.new()
try:
    bm.from_mesh(mesh)
    bmesh.ops.subdivide_edges(bm,edges=list(bm.edges),cuts=3,use_grid_fill=True)
    bm.to_mesh(mesh)
finally:
    bm.free()
mesh.update()
ctx.view_layer.update()
ctx.window_manager.agama_game.budget = 32
session.game_limit = True
report = run("Resize body to 1x1x1")
assert report["status"] == "completed" and not report["remaining"],report
assert report["checkpoints"][0]["before"]["asset/triangle_budget"] > 0
assert job.objects["body"].modifiers[0].type == "DECIMATE" and job.objects["body"].data == mesh
assert engine.inspect_asset(ctx,job.id)[0][0]["triangles"] <= 32
probe("dense box", report)
Path("repair-probes.json").write_text(json.dumps({"blender":bpy.app.version_string,
    "provider":"deterministic-brief","probes":research_probes}, indent=2),encoding="utf-8")
print("INSTALLED SELF-CORRECTION PASSED", bpy.app.version_string, flush=True)
