"""Display the installed panel, capture its result, then exercise the real undo stack."""

import math
import importlib
import json
import os
from pathlib import Path
import traceback

import bpy
from mathutils import Euler

bpy.context.preferences.view.show_splash = False
bpy.context.preferences.filepaths.temporary_directory = str(Path("scratch").resolve())


def steps():
    ctx = bpy.context
    window = ctx.window_manager.windows[0]
    area = next(a for a in window.screen.areas if a.type == "VIEW_3D")
    space = area.spaces.active
    space.show_region_ui = True
    space.overlay.show_overlays = False
    space.shading.color_type = "MATERIAL"
    space.region_3d.view_perspective = "ORTHO"
    space.region_3d.view_rotation = Euler((math.radians(84), 0, math.radians(-12))).to_quaternion()
    space.region_3d.view_distance = 6.7
    space.region_3d.view_location = (0.25, 0, 0.39)
    ctx.scene.objects["Cube"].hide_set(True)
    area.tag_redraw()
    yield
    region = next(r for r in area.regions if r.type == "UI")
    region.active_panel_category = "Agama AI"
    base_names = set(ctx.scene.objects.keys())
    with ctx.temp_override(window=window, area=area):
        assert bpy.ops.ed.undo_push(message="Before demo") == {'FINISHED'}
        assert bpy.ops.agama.generate('EXEC_DEFAULT', True) == {'FINISHED'}
    generated = set(ctx.scene.objects.keys()) - base_names
    assert len(generated) == 4
    area.tag_redraw()
    yield
    assert region.active_panel_category == "Agama AI"
    with ctx.temp_override(window=window, area=area):
        assert bpy.ops.screen.screenshot(filepath=str(Path("viewport.png").resolve())) == {'FINISHED'}
        assert bpy.ops.ed.undo() == {'FINISHED'}
    yield
    assert set(ctx.scene.objects.keys()) == base_names
    with ctx.temp_override(window=window, area=area):
        assert bpy.ops.ed.redo() == {'FINISHED'}
    yield
    assert set(ctx.scene.objects.keys()) == base_names | generated
    if os.getenv("AGAMA_TEST_MODE") == "demo":
        session = ctx.window_manager.agama_session
        session.mode, session.share = 'DEMO', True
        session.dev_pairing = True
        session.token = os.environ["AGAMA_TEST_PAIRING"]
        session.port = int(os.environ["AGAMA_TEST_PORT"])
        with ctx.temp_override(window=window, area=area):
            assert bpy.ops.agama.request_plan() == {'FINISHED'}
        for _ in range(20):
            yield
            if session.failed or session.usage:
                break
        assert not session.failed and session.usage, (session.status, session.detail)
        remote_names = set(ctx.scene.objects.keys()) - base_names - generated
        assert len(remote_names) == 1
        with ctx.temp_override(window=window, area=area):
            assert bpy.ops.ed.undo() == {'FINISHED'}
        yield
        assert set(ctx.scene.objects.keys()) == base_names | generated
        ui = importlib.import_module("bl_ext.user_default.agama_ai.ui")
        session = ctx.window_manager.agama_session
        session.mode, session.refine = 'BRIEF', False
        session.visual = True
        session.prompt = "Folio: base cube 0.73x0.39x0.075 at 0,0,0"
        with ctx.temp_override(window=window, area=area):
            assert bpy.ops.agama.request_plan() == {'FINISHED'}
        seen_step = False
        for _ in range(24):
            yield
            seen_step |= session.status.startswith("Step ")
            if ui._pending is None:
                break
        assert seen_step and not session.failed and session.status.startswith("Completed"), session.detail
        assert "Visual review" in session.review_text and not session.visual
        assert bpy.ops.agama.copy_quality.poll()
        report = json.loads(session.quality_json)
        assert report["status"] == "completed" and not report["remaining"]
        assert report["usage"]["estimated_usd"] == 0 and report["checkpoints"]
        assert "0 open checks" in session.quality_summary
        asset_name = session.detail
        assert len(bpy.data.collections[asset_name].objects[0].modifiers) == 1
        with ctx.temp_override(window=window, area=area):
            assert bpy.ops.ed.undo() == {'FINISHED'}
        yield
        assert len(bpy.data.collections[asset_name].objects[0].modifiers) == 0
        with ctx.temp_override(window=window, area=area):
            assert bpy.ops.ed.redo() == {'FINISHED'}
        yield
        assert len(bpy.data.collections[asset_name].objects[0].modifiers) == 1
    session = ctx.window_manager.agama_session
    session.mode = "GAME"
    area.tag_redraw()
    yield
    assert region.active_panel_category == "Agama AI" and ctx.window_manager.agama_game.budget > 0
    session.mode = "RENDER"
    area.tag_redraw()
    yield
    assert region.active_panel_category == "Agama AI" and ctx.window_manager.agama_render.width > 0
    assert bpy.ops.agama.present.poll()
    session.mode = "ORGANIC"
    ctx.window_manager.agama_organic.study = "figure"
    area.tag_redraw()
    yield
    previous = set(ctx.scene.objects.keys())
    with ctx.temp_override(window=window, area=area):
        assert bpy.ops.ed.undo_push(message="Before organic figure") == {'FINISHED'}
        assert bpy.ops.agama.organic_build('EXEC_DEFAULT', True) == {'FINISHED'}
    new_objects = set(ctx.scene.objects.keys()) - previous
    assert any(ctx.scene.objects[name].type == 'ARMATURE' for name in new_objects)
    with ctx.temp_override(window=window, area=area):
        assert bpy.ops.ed.undo() == {'FINISHED'}
    yield
    assert set(ctx.scene.objects.keys()) == previous
    with ctx.temp_override(window=window, area=area):
        assert bpy.ops.ed.redo() == {'FINISHED'}
    yield
    assert set(ctx.scene.objects.keys()) == previous | new_objects
    Path("ui-passed").touch()
    print("BLENDER UI PASSED", bpy.app.version_string, flush=True)


sequence = steps()


def advance():
    try:
        next(sequence)
        return 0.8
    except StopIteration:
        pass
    except Exception:
        traceback.print_exc()
    bpy.ops.wm.quit_blender()
    return None


bpy.app.timers.register(advance, first_interval=1.5)
