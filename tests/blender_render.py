"""Installed extension acceptance, including the authenticated planner-to-render handoff."""

import importlib
import json
import os
from pathlib import Path
import time

import bpy

ui = importlib.import_module("bl_ext.user_default.agama_ai.ui")
render_ui = ui.render_ui
ctx = bpy.context
s = ctx.window_manager.agama_render
session = ctx.window_manager.agama_session
session.mode = "RENDER"
s.source = "BRIEF"
session.prompt = (
    "Mushroom table lamp: base cylinder 0.40x0.40x0.08 at 0,0,0.04; "
    "stem cylinder 0.085x0.085x0.49 at 0,0,0.325; "
    "shade cylinder 0.58x0.58x0.11 at 0,0,0.625; "
    "finial cylinder 0.10x0.10x0.05 at 0,0,0.705"
)
session.dev_pairing = True
session.token, session.port = (
    os.environ["AGAMA_TEST_PAIRING"],
    int(os.environ["AGAMA_TEST_PORT"]),
)
cube = ctx.active_object
shape = [tuple(v.co) for v in cube.data.vertices]
lights = list(bpy.data.lights)
camera = ctx.scene.camera
out = Path("render acceptance").resolve()
out.mkdir()
s.directory = str(out)
s.style, s.finish = "PRODUCT", "GLAZE"
s.width, s.height, s.samples, s.fstop = 480, 360, 12, 8
s.preset = "Lamp product study"
assert bpy.ops.agama.render_preset(action="SAVE") == {"FINISHED"}, s.status
s.style, s.samples = "STUDIO", 1
assert bpy.ops.agama.render_preset(action="LOAD") == {"FINISHED"}, s.status
assert (s.style, s.samples, s.finish) == ("PRODUCT", 12, "GLAZE")
assert bpy.ops.agama.present() == {"FINISHED"}, s.status
job = ui._pending
assert job and job.presentation
deadline = time.monotonic() + 90
while ui._pending:
    assert time.monotonic() < deadline
    ui.poll_result()
    time.sleep(0.025)
assert render_ui.active and not session.failed, (s.status, session.detail)


def finish():
    deadline = time.monotonic() + 210
    while render_ui.active:
        assert time.monotonic() < deadline
        render_ui.poll()
        time.sleep(0.08)
    assert s.result, s.status
    path = Path(s.result)
    report = json.loads((path / "RenderReport.json").read_text())
    assert (
        report["status"] == "completed"
        and report["parts"] == 4
        and report["triangles"] > 50
    )
    assert report["final"]["contrast"] > 0.015
    return path, report


still, product = finish()
assert product["review"]["accepted"], product["review"]
assert product["review"]["retained"]["extent"] > product["review"]["before"]["extent"]
root = ui.root_for(ctx.scene, job.asset)
ctx.view_layer.objects.active = root.all_objects[0]
s.source = "SELECTED"
assert bpy.ops.agama.present() == {"FINISHED"}, s.status
temp = Path(render_ui.active.temp.name)
process = render_ui.active.process
assert bpy.ops.agama.cancel_render() == {"FINISHED"}
assert (
    not temp.exists() and process.poll() is not None and list(out.iterdir()) == [still]
)
# Force the deadline and then edit the source during a real short render.
s.width = s.height = 80
s.samples, s.style, s.finish = 2, "STUDIO", "WALNUT"
assert bpy.ops.agama.present() == {"FINISHED"}, s.status
render_ui.active.started -= s.seconds + 1
render_ui.poll()
assert not render_ui.active and not s.result and "time limit" in s.status
assert bpy.ops.agama.present() == {"FINISHED"}, s.status
part = ctx.active_object
x_before = part.location.x
part.location.x += 0.1
ctx.view_layer.update()
deadline = time.monotonic() + 120
while render_ui.active:
    assert time.monotonic() < deadline
    render_ui.poll()
    time.sleep(0.05)
assert not s.result and "Source asset changed" in s.status, s.status
part.location.x = x_before
ctx.view_layer.update()
assert list(out.iterdir()) == [still]
s.width = s.height = 128
s.samples, s.frames = 4, 4
s.style, s.finish = "CINEMATIC", "BRASS"
if os.getenv("AGAMA_TEST_EEVEE"):
    s.engine = "BLENDER_EEVEE_NEXT"
hdr = Path("fixture.hdr").resolve()
hdr.write_bytes(
    b"#?RADIANCE\nFORMAT=32-bit_rle_rgbe\n\n-Y 2 +X 4\n"
    + bytes((95, 110, 128, 128)) * 8
)
s.hdri, s.credit = str(hdr), "Agama integration test, generated RGBE pixels, CC0"
assert bpy.ops.agama.present() == {"CANCELLED"} and not render_ui.active
s.embed = True
assert bpy.ops.agama.present() == {"FINISHED"}, s.status
animated, motion = finish()
frames = sorted((animated / "frames").glob("*.png"))
assert len(frames) == 4 and len({p.read_bytes() for p in frames}) >= 3
assert motion["environment"]["size"] == [4, 2]
assert ctx.scene.camera == camera and list(bpy.data.lights) == lights
assert [tuple(v.co) for v in cube.data.vertices] == shape
hdr.unlink()
bpy.ops.wm.open_mainfile(filepath=str(animated / "Presentation.blend"))
scene = bpy.context.scene
assert scene.frame_end == 4 and scene.camera.data.dof.use_dof
assert scene.render.engine == motion["options"]["engine"]
assert len(bpy.data.collections["Subject"].objects) == 4
assert len(bpy.data.collections["Lighting"].objects) == 3
assert any(im.packed_file for im in bpy.data.images)
for obj in bpy.data.collections["Subject"].objects:
    assert (
        obj.type == "MESH"
        and len(obj.data.vertices)
        and obj.modifiers[0].type == "BEVEL"
    )
    assert obj.modifiers[1].type == "SUBSURF" and obj.modifiers[1].render_levels == 1
    types = {n.type for n in obj.data.materials[0].node_tree.nodes}
    assert {"TEX_NOISE", "BUMP", "VALTORGB", "BSDF_PRINCIPLED"} <= types
camera_at_one = scene.camera.matrix_world.translation.copy()
scene.frame_set(2)
assert (scene.camera.matrix_world.translation - camera_at_one).length > 0.1
print(
    "RENDER ACCEPTANCE PASSED",
    product["review"],
    motion["options"]["engine"],
    flush=True,
)
