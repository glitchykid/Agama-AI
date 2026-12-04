"""Run inside Blender from an installed ZIP with isolated preferences."""

import importlib
import json
import math
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import addon_utils
import bpy

PACKAGE = "bl_ext.user_default.agama_ai"
assert addon_utils.check(PACKAGE)[1], "Installed extension was not enabled at startup"
extension = importlib.import_module(PACKAGE)
assert Path(extension.__file__).resolve().is_relative_to(Path(bpy.utils.user_resource("EXTENSIONS")).resolve())
contract = importlib.import_module(PACKAGE + ".contract")
modeling = importlib.import_module(PACKAGE + ".modeling")
provider = importlib.import_module(PACKAGE + ".provider")
execution = importlib.import_module(PACKAGE + ".execution")
ctx = bpy.context


def cmd(tool, **args):
    return {"tool": tool, "args": args}


def encode(*commands):
    return json.dumps({"version": 1, "commands": commands}).encode()


def run(*commands):
    return execution.execute_plan(ctx, uuid4().hex, encode(*commands))


def data_snapshot():
    return tuple(frozenset(item.as_pointer() for item in group) for group in
                 (bpy.data.collections, bpy.data.objects, bpy.data.meshes, bpy.data.materials))


def scene_snapshot(obj):
    return (obj.name, obj.data.name, tuple(obj.location), tuple(v.co[:] for v in obj.data.vertices),
            tuple(c.name for c in obj.users_collection), tuple(ctx.selected_objects),
            ctx.view_layer.objects.active, ctx.mode)


def run_tests():
    from tempfile import TemporaryDirectory

    worker = importlib.import_module(PACKAGE + ".offline_worker")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        assert worker.progress_message(folder) is None
        worker.stage(folder, "Preparing")
        with patch.object(Path, "replace", side_effect=PermissionError):
            worker.stage(folder, "Preview")
        assert worker.progress_message(folder) == "Preparing"
        with patch.object(Path, "read_text", side_effect=PermissionError):
            assert worker.progress_message(folder) is None
        worker.stage(folder, "Rendering")
        assert worker.progress_message(folder) == "Rendering"
    assert set(modeling.HANDLERS) == set(contract.TOOLS)
    panel = bpy.types.AGAMA_PT_modeling
    assert (panel.bl_space_type, panel.bl_region_type, panel.bl_category) == ("VIEW_3D", "UI", "Agama AI")
    assert bpy.ops.agama.generate.poll()
    cube = bpy.data.objects["Cube"]
    cube.name = "Blade"
    cube.location.x = 7
    original = scene_snapshot(cube)
    if not bpy.app.online_access:
        settings = ctx.window_manager.agama_session
        settings.mode = 'LIVE'
        assert bpy.ops.agama.request_plan() == {'CANCELLED'}
        assert "Online Access" in settings.detail and settings.failed
        settings.mode = 'OFFLINE'

    # UI entry, failure, second generation and saved user data.
    session = ctx.window_manager.agama_session
    session.prompt = " "
    before = data_snapshot()
    assert bpy.ops.agama.generate() == {'CANCELLED'} and session.failed
    assert session.detail and data_snapshot() == before
    session.prompt = provider.DEFAULT_PROMPT
    assert bpy.ops.agama.generate() == {'FINISHED'}
    first = bpy.data.collections[session.detail]
    assert len(first.objects) == 4 and len(session.status) > 0 and not session.failed
    first_obj = next(o for o in first.objects if o["agama_id"] == "blade")
    first_obj.name = "User renamed the crystal"
    assert bpy.ops.agama.generate() == {'FINISHED'}
    assert bpy.data.collections[session.detail] != first
    assert first_obj.name == "User renamed the crystal" and len(first.objects) == 4
    assert scene_snapshot(cube) == original

    # Real mesh data, closed surfaces, shader values, evaluated live bevel and bounds.
    payload = provider.DeterministicDemoProvider().plan("demo")
    job = uuid4().hex
    result = execution.execute_plan(ctx, job, payload)
    assert result["status"] == "completed", result
    assert len(result["steps"]) == 13
    parts = {obj["id"]: obj for obj in result["objects"]}
    assert parts.keys() == {"blade", "guard", "grip", "pommel"}
    for report in parts.values():
        assert report["type"] == "MESH" and report["job_id"] == job
        assert report["base"]["vertices"] >= 12 and report["base"]["triangles"] > 10
        assert all(report["base"][key] > 0 for key in ("vertices", "edges", "polygons", "triangles"))
        assert all(n > 0 for n in report["world_bounds"]["dimensions"])
        assert report["integrity"] == dict(finite_coordinates=True, boundary_edges=0, non_manifold_edges=0,
                                           inconsistent_winding_edges=0, loose_vertices=0, degenerate_faces=0)
        obj = bpy.data.objects[report["name"]]
        mat = obj.data.materials[0]
        assert report["materials"] == [mat.name]
        assert mat.node_tree.nodes.get("Principled BSDF").inputs["Metallic"].default_value == mat.metallic
    assert parts["blade"]["base"]["vertices"] == 17
    assert math.isclose(parts["blade"]["world_bounds"]["max"][2], 2.12, abs_tol=0.0001)
    guard = parts["guard"]
    assert guard["modifiers"][0]["type"] == 'BEVEL'
    assert guard["evaluated"]["triangles"] > guard["base"]["triangles"]
    # Moving or renaming the result in the Outliner must not make a retry duplicate the job.
    moved = bpy.data.collections[result["collection"]]
    moved.name = "User organized this job"
    first.children.link(moved)
    ctx.scene.collection.children.unlink(moved)
    before = data_snapshot()
    assert execution.execute_plan(ctx, job, payload)["status"] == "already_applied"
    conflict = execution.execute_plan(ctx, job, encode(cmd("collection.create", id="part")))
    assert conflict["error"]["code"] == "job_conflict" and data_snapshot() == before

    # Exercise every tool, including operations absent from the decorative fixture.
    block = cmd("primitive.create", id="block", shape="cube")
    tools = run(block, cmd("collection.create", id="detail"),
                cmd("object.collect", object="block", collection="detail"),
                cmd("mesh.extrude", object="block", face=0, distance=0.25),
                cmd("mesh.inset", object="block", face=0, thickness=0.05),
                cmd("object.transform", object="block", location=[2, 3, 4], rotation_deg=[0, 0, 90],
                    scale=[1, 2, 1]), cmd("modifier.subdivision", object="block", levels=1),
                cmd("object.inspect", object="block"),
                cmd("primitive.create", id="round", shape="cylinder"),
                cmd("modifier.mirror", object="round", axis="Y"))
    assert tools["status"] == "completed", tools
    block_info, cylinder = tools["objects"]
    assert block_info["base"]["polygons"] == 14 and block_info["base"]["vertices"] == 16
    assert block_info["scale"] == [1, 2, 1] and block_info["location"] == [2, 3, 4]
    assert math.isclose(block_info["rotation_deg"][2], 90, abs_tol=0.0001)
    assert block_info["evaluated"]["triangles"] > block_info["base"]["triangles"]
    assert block_info["integrity"]["non_manifold_edges"] == 0
    assert tools["steps"][7]["inspection"]["base"] == block_info["base"]
    assert cylinder["base"]["vertices"] == 32 and cylinder["modifiers"][0]["type"] == "MIRROR"
    root = bpy.data.collections[tools["collection"]]
    assert bpy.data.objects[block_info["name"]] in root.children[0].objects.values()

    # Preflight rejects foreign IDs. A late face error and a post-link failure roll back all ID types.
    before = data_snapshot()
    failed = run(cmd("object.inspect", object="blade"))
    assert failed["error"]["code"] == "unknown_reference" and failed["error"]["step"] == 0
    failed = run(block, cmd("collection.create", id="nested"),
                 cmd("material.create", id="m", color=[0, 0, 0], metallic=0, roughness=1),
                 cmd("mesh.inset", object="block", face=99, thickness=1))
    assert failed["error"]["code"] == "invalid_face" and failed["error"]["step"] == 3
    assert data_snapshot() == before
    with patch.object(execution, "inspect_object", side_effect=RuntimeError("test final inspection error")):
        failed = run(block)
    assert failed["error"]["code"] == "blender_error" and data_snapshot() == before
    ticks = iter([False, False, True])
    stopped = execution.execute_plan(ctx, uuid4().hex, encode(block), lambda: next(ticks))
    assert stopped["error"]["code"] == "cancelled" and data_snapshot() == before
    with patch.object(execution.time, "monotonic", side_effect=[0, 0, execution.MAX_SECONDS + 1]):
        stopped = run(block)
    assert stopped["error"]["code"] == "time_limit" and data_snapshot() == before
    assert scene_snapshot(cube) == original

    # Repeated disable/enable and Edit Mode must preserve both source and generated meshes.
    bpy.ops.object.mode_set(mode='EDIT')
    assert not bpy.ops.agama.generate.poll()
    bpy.ops.object.mode_set(mode='OBJECT')
    for _ in range(2):
        addon_utils.disable(PACKAGE)
        assert not hasattr(bpy.types, "AGAMA_PT_modeling")
        assert not hasattr(bpy.types.WindowManager, "agama_session")
        assert first_obj.name in bpy.data.objects
        addon_utils.enable(PACKAGE)
        assert hasattr(bpy.types, "AGAMA_PT_modeling") and bpy.ops.agama.generate.poll()
    print("BLENDER SMOKE PASSED", bpy.app.version_string, {k: v["evaluated"]["triangles"]
                                                          for k, v in parts.items()})


run_tests()
