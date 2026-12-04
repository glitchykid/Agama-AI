"""Installed Game Ready entry point, real texture projection and cold format imports."""

import importlib
import json
from pathlib import Path
import time
from uuid import uuid4

import bmesh
import bpy
import numpy as np

prefix = "bl_ext.user_default.agama_ai."
modeling = importlib.import_module(prefix + "modeling")
game = importlib.import_module(prefix + "game_ui")
ctx = bpy.context
sentinel = ctx.active_object
job = modeling.Job(uuid4().hex)
ctx.scene.collection.children.link(job.root)
for key in ("plinth", "orb"):
    modeling.primitive_create(job, key, "cube")
    obj = job.objects[key]
    bm = bmesh.new()
    try:
        if key == "plinth":
            bm.from_mesh(obj.data)
            bmesh.ops.subdivide_edges(bm, edges=list(bm.edges), cuts=2, use_grid_fill=True)
            obj.scale = (1.3, 1, 0.25)
        else:
            bmesh.ops.create_uvsphere(bm, u_segments=24, v_segments=12, radius=0.4)
            obj.location.z = 0.48
        bm.to_mesh(obj.data)
    finally:
        bm.free()
    if key == "orb":
        for p in obj.data.polygons:
            p.use_smooth = True
    modeling.material_create(
        job,
        key,
        (0.32, 0.06, 0.02) if key == "orb" else (0.05, 0.25, 0.45),
        0.7 if key == "orb" else 0.1,
        0.38,
    )
    modeling.material_assign(job, key, key)
    obj.location.x += 3
ctx.view_layer.objects.active = job.objects["orb"]
ctx.view_layer.update()
ctx.window_manager.agama_session.mode = "GAME"
s = ctx.window_manager.agama_game
folder = Path("game acceptance").resolve()
folder.mkdir()
s.directory = str(folder)
s.budget = 300
s.resolution = "64"
s.density = 1
s.tolerance = 12


def run():
    current = ctx.active_object
    original = game.snapshot(ctx, job.id)
    original_selection = list(ctx.selected_objects)
    assert bpy.ops.agama.prepare_game() == {"FINISHED"}, s.status
    deadline = time.monotonic() + 125
    while game.active and time.monotonic() < deadline:
        game.poll()
        time.sleep(0.1)
    assert game.active is None, s.status
    assert game.snapshot(ctx, job.id) == original
    assert ctx.active_object == current and list(ctx.selected_objects) == original_selection
    assert ctx.scene.objects.get(sentinel.name) == sentinel
    assert not list(folder.glob(".agama-work-*"))
    return json.loads(s.report)


def encoded_image(path):
    im = bpy.data.images.load(str(path), check_existing=False)
    try:
        im.colorspace_settings.name = "Non-Color"
        pixels = np.empty(len(im.pixels), np.float32)
        im.pixels.foreach_get(pixels)
        return np.rint(255 * pixels.reshape(-1, 4)).astype(int)
    finally:
        bpy.data.images.remove(im)


for profile in ("UNITY", "UNREAL"):
    s.profile = profile
    s.formats = {"GLB", "GLTF", "FBX"} if profile == "UNITY" else {"FBX"}
    data = run()
    assert data["status"] == "passed", (s.status, data)
    package = Path(s.result)
    assert (package / "Editable.blend").is_file()
    assert json.loads((package / "GameReadyReport.json").read_text()) == data
    assert len(data["levels"]) == 2
    base, lod = data["levels"]
    assert data["high_triangles"] > base["triangles"] > lod["triangles"] > 0
    assert base["triangles"] <= s.budget and lod["triangles"] <= base["triangles"] * s.lod_ratio
    assert base["bake"]["ao_min"] < base["bake"]["ao_max"] and base["bake"]["normal_z_min"] < 0.9999
    assert all(
        level["uv"]["overlapping_pairs"] == 0 and level["uv"]["below_density"] == 0 for level in (base, lod)
    )
    assert any(p["method"] == "six planar quads" for p in base["parts"])
    assert any(p["attempts"] for p in base["parts"])
    assert len(list((package / "maps").glob("*.png"))) == 8
    assert all(o["triangles"] <= 255 for o in data["collision"].values())
    png = package / "maps"
    rgb = encoded_image(png / "Prop_LOD0_BaseColor.png")[:, :3]
    assert np.any(np.all(rgb == [153, 69, 39], axis=1)) and np.any(np.all(rgb == [63, 137, 179], axis=1))
    if profile == "UNREAL":
        normal = encoded_image(png / "Prop_LOD0_Normal.png")
        dx = encoded_image(png / "Prop_LOD0_NormalDX.png")
        assert np.max(np.abs(255 - normal[:, 1] - dx[:, 1])) <= 1
        assert "UCX_Prop_LOD0_00" in data["roundtrip"]["fbx/Prop_LOD0.fbx"]
    else:
        orm = encoded_image(png / "Prop_LOD0_ORM.png")
        mask = encoded_image(png / "Prop_LOD0_UnityMask.png")
        assert np.array_equal(orm[:, 2], mask[:, 0]) and np.max(np.abs(255 - orm[:, 1] - mask[:, 3])) <= 1
        document = json.loads((package / "gltf/Prop_LOD0.gltf").read_text())
        m = document["materials"][0]
        assert (
            "occlusionTexture" in m
            and "normalTexture" in m
            and "metallicRoughnessTexture" in m["pbrMetallicRoughness"]
        )
    print(
        "GAME PACKAGE",
        profile,
        data["high_triangles"],
        base["triangles"],
        lod["triangles"],
        sorted(data["roundtrip"]),
        base["bake"],
        flush=True,
    )

prior = set(folder.iterdir())
s.density = 10000
assert run()["status"] == "failed" and set(folder.iterdir()) == prior
assert bpy.ops.agama.prepare_game() == {"FINISHED"}
assert bpy.ops.agama.cancel_game() == {"FINISHED"} and set(folder.iterdir()) == prior

# A centimetre-scale marker has two explicitly stacked source UV triangles and a reflected transform.
folder = Path("marker acceptance").resolve()
folder.mkdir()
s.directory = str(folder)
s.density, s.lods, s.collision, s.source_uv, s.formats = 1, 0, False, True, {"GLB"}
ctx.scene.unit_settings.system = "METRIC"
ctx.scene.unit_settings.scale_length = 0.01
job = modeling.Job(uuid4().hex)
ctx.scene.collection.children.link(job.root)
modeling.mesh_create(job, "marker", [(0, 0, 0), (2, 0, 0), (0, 2, 0), (2, 2, 0)], [(0, 1, 2), (1, 3, 2)])
obj = job.objects["marker"]
obj.scale.x = -2
ctx.view_layer.objects.active = obj
layer = obj.data.uv_layers.new(name="ArtistUV")
for i, uv in enumerate(((0, 0), (1, 0), (0, 1)) * 2):
    layer.data[i].uv = uv
tags = obj.data.attributes.new("agama_uv_stack", "INT", "FACE")
tags.data.foreach_set("value", [7, 7])
ctx.view_layer.update()
data = run()
assert data["status"] == "passed" and data["source_uv"]["marker"]["approved_stacks"] == 1, data
assert data["levels"][0]["uv"]["approved_stacks"] == 0
limit = data["roundtrip"]["glb/Prop_LOD0.glb"]["Prop_LOD0"]["bounds_m"]
assert abs(limit[1][0] - limit[0][0] - 0.04) < 1e-5
tags.data[1].value = 0
obj.data.update()
ctx.view_layer.update()
assert run()["status"] == "failed" and len(list(folder.iterdir())) == 1
tags.data[1].value = 7
obj.data.update()
ctx.view_layer.update()
assert bpy.ops.agama.prepare_game() == {"FINISHED"}
obj.location.y += 1
ctx.view_layer.update()
deadline = time.monotonic() + 120
while game.active and time.monotonic() < deadline:
    game.poll()
    time.sleep(0.1)
assert not game.active and "changed" in s.status and len(list(folder.iterdir())) == 1
print("INSTALLED GAME READY PASSED", bpy.app.version_string, flush=True)
