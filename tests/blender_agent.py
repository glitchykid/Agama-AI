"""Exercise the installed v2 client, FastAPI planner and actual checkpoint geometry."""

import importlib
import json
import os
from pathlib import Path
import time
from uuid import uuid4

import bpy

ui = importlib.import_module("bl_ext.user_default.agama_ai.ui")
engine = importlib.import_module("bl_ext.user_default.agama_ai.agent_engine")
session = bpy.context.window_manager.agama_session
live = os.environ["AGAMA_TEST_MODE"] == "live"
session.mode = "AGENT" if live else "BRIEF"
session.token, session.port = os.environ["AGAMA_TEST_PAIRING"], int(os.environ["AGAMA_TEST_PORT"])
fixtures = json.loads((Path(__file__).parent / "fixtures/agent_prompts.json").read_text())
user_cube = bpy.context.active_object
user_shape = [tuple(v.co) for v in user_cube.data.vertices]


def generate(prompt, cancel_after_first=False):
    session.prompt = prompt
    assert bpy.ops.agama.request_plan() == {"FINISHED"}, session.detail
    task = ui._pending
    stages = []
    deadline = time.monotonic() + 185
    while ui._pending and time.monotonic() < deadline:
        previous = task.revision
        ui.poll_result()
        if task.revision != previous:
            stages.append(session.status)
            if cancel_after_first:
                assert bpy.ops.agama.cancel_plan() == {"FINISHED"}
                break
        time.sleep(0.025)
    assert ui._pending is None and not session.failed, (session.status, session.detail, stages)
    root = engine.root_for(bpy.context.scene, task.asset)
    assert root and "agama_checkpoint" in root
    if not cancel_after_first:
        assert session.detail == root.name and task.detailed and not task.error
        assert ui.ac.deviations(task.targets, task.observation) == []
        assert "tokens" in session.usage
    print("AGENT CHECK", root.name, stages, session.status, session.usage, flush=True)
    return task, stages, root


def dimensions(values, target):
    assert all(abs(a - b) <= max(0.005, 0.04 * b) for a, b in zip(values, target)), (values, target)


assets = []
for case in fixtures:
    task, stages, root = generate(case["prompt" if live else "brief"])
    assert "Blockout" in stages[0] and any("Detail" in s for s in stages)
    assert len(root.all_objects) >= len(case["parts"])
    rows = {r["id"]: r for r in task.observation}
    assert all(r["triangles"] > 0 for r in rows.values())
    dimensions(rows[case["measured_part"]]["size"], case["size"])
    if not live:
        assert set(rows) == set(case["parts"]) and any("Repair" in s for s in stages)
        assert all(r["modified"] and r["base_faces"] > 0 for r in rows.values())
    assets.append(root)
assert len(set(assets)) == len(fixtures)

# Refinement must preserve object identity, selection of scope and unaffected parts.
first = fixtures[0]
objs = engine.owned(bpy.context.scene, assets[0])
bpy.context.view_layer.objects.active = objs[first["measured_part"]]
before, _ = engine.inspect_asset(bpy.context, assets[0]["agama_job"])
session.refine = True
task, _, root = generate(first["edit" if live else "brief_edit"])
assert root == assets[0] and engine.owned(bpy.context.scene, root) == objs
rows = {r["id"]: r for r in task.observation}
dimensions(rows[first["measured_part"]]["size"], first["edited_size"])
for row in before:
    if row["id"] != first["measured_part"]:
        assert rows[row["id"]] == row
session.refine = False
assert user_shape == [tuple(v.co) for v in user_cube.data.vertices]

if not live:
    # A one-corner deformation keeps the box extents but breaks geometric reflection.
    east = objs["east"]
    assert "west" in rows["east"]["mirror_matches"]
    east.data.vertices[0].co.z *= 0.4
    east.data.update()
    bpy.context.view_layer.update()
    changed, _ = engine.inspect_asset(bpy.context, assets[0]["agama_job"])
    changed_east = next(r for r in changed if r["id"] == "east")
    dimensions(changed_east["size"], rows["east"]["size"])
    assert "west" not in changed_east["mirror_matches"]
    task, stages, root = generate(fixtures[-1]["brief"], cancel_after_first=True)
    assert len(stages) == 1 and len(root.objects) == 4
    transport = importlib.import_module("bl_ext.user_default.agama_ai.transport")
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        snapshot = transport.exchange(session.port, session.token, "GET", "/v2/tasks/" + task.job_id)
        if snapshot["status"] == "cancelled":
            break
        time.sleep(0.1)
    assert snapshot["status"] == "cancelled"
    rows, stamp = engine.inspect_asset(bpy.context, task.asset)
    assert not any(r["modified"] for r in rows)

    def cmd(tool, **args):
        return {"tool": tool, "args": args}

    def batch(*commands):
        ids = sorted({c["args"].get("id", c["args"].get("object")) for c in commands})
        return {
            "stage": "detail",
            "steps": [{"stage": "detail", "parts": ids, "goal": "Exercise the tool batch."}],
            "targets": [],
            "reason": "Exercise incremental tools.",
            "commands": list(commands),
        }

    def apply(rev, action, saved):
        return engine.apply_batch(bpy.context, task.asset, edit_id, rev, action, saved)

    edit_id = uuid4().hex
    target = root.objects[0]
    key = target["agama_id"]
    data = target.data
    curve = cmd("curve.create", id="rail", points=[[0, 0, 0], [0.5, 0.1, 0.3], [1, 0, 0]], radius=0.025)
    deform = cmd("mesh.offset_vertex", object=key, vertex=0, offset=[0.01, 0, 0])
    failure = cmd("mesh.extrude", object=key, face=200, distance=0.1)
    counts = tuple(map(len, (bpy.data.curves, bpy.data.materials, bpy.data.meshes)))
    budget = engine.MEMORY_BYTES
    try:
        engine.MEMORY_BYTES = sum(engine.units(o) for o in root.objects)
        limited, limited_stamp, error = apply(1, batch(curve), stamp)
        assert error and "budget" in error and limited == rows and limited_stamp == stamp
    finally:
        engine.MEMORY_BYTES = budget
    restored, restored_stamp, error = apply(1, batch(deform, curve, failure), stamp)
    assert error and "Face index" in error, error
    assert restored == rows, (restored, rows)
    assert restored_stamp == stamp and target.data == data
    assert counts == tuple(map(len, (bpy.data.curves, bpy.data.materials, bpy.data.meshes)))
    action = batch(
        curve,
        deform,
        cmd("modifier.solidify", object=key, thickness=0.02),
        cmd("material.tint", object=key, color=[0.2, 0.3, 0.4]),
    )
    after, new_stamp, error = apply(2, action, stamp)
    assert error is None, error
    assert len(after) == len(rows) + 1 and any(r["kind"] == "CURVE" and r["triangles"] > 0 for r in after)
    assert target.modifiers[0].type == "SOLIDIFY" and len(target.data.materials) == 1
    assert apply(2, action, stamp) == (after, new_stamp, None)
    reshape = batch(cmd("curve.set_point", object="rail", index=1, position=[0.5, 0.1, 0.6]))
    rail = engine.owned(bpy.context.scene, root)["rail"]
    reshaped, new_stamp, error = apply(3, reshape, new_stamp)
    assert error is None and engine.owned(bpy.context.scene, root)["rail"] == rail
    assert abs(rail.data.splines[0].points[1].co.z - 0.6) < 1e-5 and after != reshaped
    target.location.x += 0.25
    bpy.context.view_layer.update()
    try:
        apply(4, batch(deform), new_stamp)
    except ValueError as exc:
        assert "changed" in str(exc)
    else:
        raise AssertionError("Applied stale decision after user edit")

print("INSTALLED MULTISTAGE AGENT PASSED", session.mode, bpy.app.version_string, flush=True)
