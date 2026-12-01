"""Display the installed panel, capture its result, then exercise the real undo stack."""

import math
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
