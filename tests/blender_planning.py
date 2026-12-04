"""Exercise the installed extension, a real HTTP server and editable Blender geometry."""

import importlib
import os
import time

import bpy

ui = importlib.import_module("bl_ext.user_default.agama_ai.ui")
session = bpy.context.window_manager.agama_session
mode = os.environ["AGAMA_TEST_MODE"]
session.mode = 'LIVE' if mode == "live" else 'DEMO'
session.dev_pairing = True
session.token = os.environ["AGAMA_TEST_PAIRING"]
session.port = int(os.environ["AGAMA_TEST_PORT"])
session.share = True
assert bpy.app.online_access
assert not any(k in os.environ for k in ("OPENAI_API_KEY", "AGAMA_PROVIDER_KEY"))
assert ui.planning_summary(bpy.context.active_object)[0]["triangles"] == 12


def wait():
    # Background mode has no window event loop. Drive the same main-thread callback.
    until = time.monotonic() + 65
    while ui._pending and time.monotonic() < until:
        ui.poll_result()
        time.sleep(0.025)
    assert ui._pending is None, "Planning failed to terminate"


def generate(prompt):
    session.prompt = prompt
    before = set(bpy.data.objects.keys())
    assert bpy.ops.agama.request_plan() == {'FINISHED'}
    assert ui._pending and not bpy.ops.agama.request_plan.poll()
    wait()
    assert not session.failed, (session.status, session.detail)
    collection = bpy.data.collections[session.detail]
    objs = list(collection.all_objects)
    assert objs and all(o.type == "MESH" and len(o.data.polygons) for o in objs)
    assert set(bpy.data.objects.keys()) == before | {o.name for o in objs}
    assert "tokens" in session.usage
    # Compare editable topology and spatial proportions, independent of names and random IDs.
    signature = tuple(sorted((len(o.data.vertices), len(o.data.polygons),
                              tuple(round(x, 3) for x in o.dimensions)) for o in objs))
    print("PLANNER CHECK", mode, prompt, "objects", len(objs), "geometry", signature,
          session.usage, session.cost, flush=True)
    return signature


if mode == "live":
    prompts = ["A small square side table, with a top and four separate legs",
               "A squat terracotta planter with an open top and raised rim",
               "A desk lamp with a round base, tall stem and tilted shade"]
    assert len({generate(prompt) for prompt in prompts}) == len(prompts)
else:
    geometry = generate("Check the explicit server fixture")
    assert len(geometry) == 1 and geometry[0][:2] == (12, 10)
    before = set(bpy.data.objects.keys())
    assert bpy.ops.agama.request_plan() == {'FINISHED'}
    assert bpy.ops.agama.cancel_plan() == {'FINISHED'}
    assert ui._pending is None and set(bpy.data.objects.keys()) == before
    session.token = "x" * 48
    assert bpy.ops.agama.request_plan() == {'FINISHED'}
    wait()
    assert session.failed and "pairing" in session.detail.lower()
    assert set(bpy.data.objects.keys()) == before
print("INSTALLED SERVER INTEGRATION PASSED", mode, bpy.app.version_string)
