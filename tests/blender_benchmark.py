"""Calibrate evidence collection on a colored asymmetric mesh. No catalog task or AI call."""

import hashlib
import sys
from pathlib import Path

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from research.modeling.catalog import VIEWS
from research.modeling.evidence import inspect, studio

ctx = bpy.context
collection = bpy.data.collections.new("Calibration only")
ctx.scene.collection.children.link(collection)
cube = ctx.active_object.copy()
cube.data = cube.data.copy()
cube.name = "Editable calibration block"
cube["agama_id"] = "calibration"
collection.objects.link(cube)
cube.scale = (1, 0.4, 0.7)
cube.data.vertices[0].co.x += 0.4
mat = bpy.data.materials.new("Calibration red")
mat.use_nodes = True
mat.node_tree.nodes.get("Principled BSDF").inputs["Base Color"].default_value = (
    0.8,
    0.015,
    0.01,
    1,
)
cube.data.materials.clear()
cube.data.materials.append(mat)
ctx.view_layer.update()
tech = inspect(ctx, [cube], {"axis": "z", "extent": 1.4, "tolerance": 0.1})
assert tech["triangles"] == 12 and tech["extent_check"]["passed"]
row = tech["objects"][0]
assert (
    row["editable"]
    and row["quads"] == 6
    and row["materials"][0]["principled"]
    and row["uv"] is not None
)
folder = Path.cwd() / "calibration"
folder.mkdir()
studio(folder, collection, tech)
views = []
for name in VIEWS:
    img = bpy.data.images.load(str(folder / name))
    assert tuple(img.size) == (512, 512)
    rgba = np.empty(512 * 512 * 4, np.float32)
    img.pixels.foreach_get(rgba)
    assert np.ptp(rgba.reshape(-1, 4)[:, :3]) > 0.15
    views.append(hashlib.sha256(rgba.tobytes()).digest())
    bpy.data.images.remove(img)
assert len(set(views)) == len(VIEWS), "Expected six distinct diagnostic views"
bpy.ops.wm.open_mainfile(filepath=str(folder / "asset.blend"), load_ui=False)
assert [o.name for o in bpy.context.scene.objects if o.type == "MESH"] == [
    "Editable calibration block"
]
assert (
    bpy.context.scene.camera
    and len(bpy.data.objects["Editable calibration block"].data.vertices) == 8
)
print("Calibration passed: six distinct rendered views and isolated editable BLEND")
