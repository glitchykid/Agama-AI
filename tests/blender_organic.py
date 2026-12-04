"""Installed extension acceptance: independently measured design deltas and posed surfaces."""

import base64
import importlib
import json
import math
from collections import Counter
from copy import deepcopy
from pathlib import Path
import time

import numpy as np
from unittest.mock import patch
from uuid import uuid4

import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

pkg = "bl_ext.user_default.agama_ai."
rigging = importlib.import_module(pkg + "organic_rig")
engine = importlib.import_module(pkg + "agent_engine")
studies = importlib.import_module(pkg + "organic_studies").STUDIES
ui = importlib.import_module(pkg + "organic_ui")
ctx = bpy.context
report = {"blender": bpy.app.version_string, "stages": {}}
sentinel = ctx.active_object
selection = set(ctx.selected_objects)


def data(collection, part, kind="cage"):
    return next(
        o
        for o in collection.objects
        if o.get("organic_part") == part and o.get("organic_kind") == kind
    )


def coords(obj):
    return [
        v.co.copy()
        for v in obj.evaluated_get(ctx.evaluated_depsgraph_get()).data.vertices
    ]


def diagonal_stats(obj):
    verts = coords(obj)
    assert all(math.isfinite(v) for point in verts for v in point)
    edges = Counter()
    quads = 0
    for p in obj.data.polygons:
        assert p.area > 1e-9
        quads += len(p.vertices) == 4
        for a, b in p.edge_keys:
            edges[a, b] += 1
    assert set(edges.values()) == {2}
    assert quads / len(obj.data.polygons) >= 0.6
    assert all(
        abs(sum(g.weight for g in v.groups) - 1) < 1e-5 for v in obj.data.vertices
    )
    return len(verts)


def pose_test(obj, rig, bone_name):
    rest = coords(obj)
    assert not rigging.inspect_pose(ctx, obj)["flagged"]
    bone = rig.pose.bones[bone_name]
    bone.rotation_mode = "XYZ"
    bone.rotation_euler.x = math.radians(33)
    ctx.view_layer.update()
    posed = coords(obj)
    delta = [(b - a).length for a, b in zip(rest, posed)]
    stretch = []
    for edge in obj.data.edges:
        a, b = edge.vertices
        stretch.append((posed[a] - posed[b]).length / (rest[a] - rest[b]).length)
    assert max(delta) > 0.04 and min(delta) < 0.001
    assert min(stretch) > 0.45 and max(stretch) < 1.75, (
        bone_name,
        min(stretch),
        max(stretch),
    )
    assert (
        min(
            f.area
            for f in obj.evaluated_get(ctx.evaluated_depsgraph_get()).data.polygons
        )
        > 1e-9
    )
    bone.rotation_euler.x = 0
    ctx.view_layer.update()
    assert max((a - b).length for a, b in zip(rest, coords(obj))) < 1e-5
    return dict(
        max_displacement=round(max(delta), 4),
        min_edge_ratio=round(min(stretch), 4),
        max_edge_ratio=round(max(stretch), 4),
    )


def hits(obj, xyz, direction):
    tree = BVHTree.FromObject(obj, ctx.evaluated_depsgraph_get())
    return sum(
        tree.ray_cast(Vector(p), Vector(direction), 10)[0] is not None for p in xyz
    )


builds = {}
for name, design in studies.items():
    collection, rig = builds[name] = rigging.build(ctx, design)
    assert ctx.active_object == sentinel and set(ctx.selected_objects) == selection
    cages = [o for o in collection.objects if o.get("organic_kind") in ("cage", "web")]
    low = sum(diagonal_stats(o) for o in cages)
    dense = sum(
        len(o.data.vertices)
        for o in collection.objects
        if o.get("organic_kind") == "sculpt"
    )
    assert dense > low * 2.4
    for obj in cages:
        p = obj["organic_part"]
        if p.endswith("_m"):
            original = data(collection, p[:-2], obj["organic_kind"])
            assert (
                max(
                    (Vector((-a.x, a.y, a.z)) - b).length
                    for a, b in zip(coords(original), coords(obj))
                )
                < 1e-5
            )
    report["stages"][name] = dict(
        cage_vertices=low, sculpt_vertices=dense, bones=len(rig.data.bones)
    )


# 1. Actual half-width at the five specified frontal contour stations.
def width_error(obj):
    points = coords(obj)
    return (
        sum(
            abs(max(p.x for p in points if abs(p.z - z) < 1e-4) - target)
            for z, target in zip((0, 0.5, 1, 1.5, 2), (0.09, 0.35, 0.44, 0.22, 0.025))
        )
        / 5
    )


bad = deepcopy(studies["pod"])
for row in bad["parts"][0]["nodes"]:
    row[3] = 0.24
flat, _ = rigging.build(ctx, bad)
pod, rig = builds["pod"]
before, after = width_error(data(flat, "pod")), width_error(data(pod, "pod"))
assert before > 0.1 and after < 0.01
report["stages"]["pod"].update(contour_mae_before=before, contour_mae_after=after)
# Project a real manual edit back onto the bound cage without replacing the rest mesh.
source, cage = data(pod, "pod", "sculpt"), data(pod, "pod")
for vert in source.data.vertices:
    vert.co.x *= 1.12
source.data.update()
key = rigging.project_sculpt(cage)
assert max(v.co.x for v in key.data) > 1.09 * max(v.co.x for v in cage.data.vertices)

# 2. Measure segment ratios on the generated skeleton, including an elongated hock baseline.
bad = deepcopy(studies["runner"])
bad["ratios"] = []
bad["parts"][1]["nodes"][2][1] -= 0.32
bad_collection, bad_rig = rigging.build(ctx, bad)
runner, rig = builds["runner"]


def hind_error(rig):
    bones = rig.data.bones
    return abs(bones["hind.0"].length / bones["hind.1"].length - 1.02)


before, after = hind_error(bad_rig), hind_error(rig)
assert (
    before > 0.19
    and after < 0.045
    and rig.data.bones["hind.1"]["to_landmark"] == "hock"
)
report["stages"]["runner"].update(
    segment_error_before=before,
    segment_error_after=after,
    pose=pose_test(data(runner, "hind"), rig, "hind.1"),
)

# 3. Frontal sockets and nose are distinct from a plain head with identical landmarks.
bad = deepcopy(studies["figure"])
bad["parts"][1]["strokes"] = []
plain, _ = rigging.build(ctx, bad)
figure, rig = builds["figure"]


def nose_relief(obj):
    tree = BVHTree.FromObject(obj, ctx.evaluated_depsgraph_get())
    pts = [
        tree.ray_cast(Vector((x, 1, 1.819)), Vector((0, -1, 0)), 3)[0]
        for x in (0, -0.06, 0.06)
    ]
    assert all(p is not None for p in pts)
    return pts[0].y - (pts[1].y + pts[2].y) / 2


before, after = nose_relief(data(plain, "face")), nose_relief(data(figure, "face"))
assert after > before + 0.025, (before, after)
report["stages"]["figure"].update(
    nose_relief_before=before,
    nose_relief_after=after,
    pose=pose_test(data(figure, "arm"), rig, "arm.1"),
)

# 4. Orthographic rays through interior wing stations miss a rail-only build and hit the web.
bad = deepcopy(studies["glider"])
bad["webs"] = []
open_wing, _ = rigging.build(ctx, bad)
glider, rig = builds["glider"]
sites = [(x, y, 3) for x in (0.60, 0.80, 1.05, 1.25, 1.45) for y in (0.18, 0.25, 0.32)]


def coverage(collection):
    return sum(
        any(
            hits(o, [site], (0, 0, -1))
            for o in collection.objects
            if o.get("organic_kind") in ("cage", "web")
        )
        for site in sites
    )


before, after = coverage(open_wing), coverage(glider)
assert before <= 2 and after == len(sites)
assert not any(o.get("organic_part") == "crest_m" for o in glider.objects)
report["stages"]["glider"].update(
    wing_probe_hits_before=before,
    wing_probe_hits_after=after,
    pose=pose_test(data(glider, "membrane", "web"), rig, "leading.1"),
)

# Unusually large scale on a limb must be reported by the same validator artists use.
arm = builds["figure"][1].pose.bones["arm.1"]
arm.scale = (3, 3, 3)
ctx.view_layer.update()
assert "arm" in rigging.inspect_pose(ctx, builds["figure"][1])["flagged"]
arm.scale = (1, 1, 1)
ctx.view_layer.update()

# Exercise actual planner dispatch, editable text import and a previously unlisted guide.
part = dict(
    id="tendril",
    profile="lens",
    nodes=[
        [0, 0, 0, 0.09, 0.12],
        [0.17, 0.28, 0.4, 0.08, 0.08],
        [0.43, 0.22, 0.74, 0.015, 0.02],
    ],
    strokes=[],
)
job = uuid4().hex
_, stamp = engine.inspect_asset(ctx, job)
decision = dict(
    stage="blockout",
    reason="Test custom tendril",
    targets=[],
    steps=[dict(stage="blockout", goal="Form a tendril", parts=["tendril"])],
    commands=[dict(tool="organic.loft", args=part)],
)
rows, _, _ = engine.apply_batch(ctx, job, "organic-acceptance", 1, decision, stamp)
assert rows[0]["id"] == "tendril" and rows[0]["triangles"] > 70
obj = engine.root_for(ctx.scene, job).objects[0]
for selected in list(ctx.selected_objects):
    selected.select_set(False)
obj.select_set(True)
ctx.view_layer.objects.active = obj
state = ctx.window_manager.agama_organic
assert bpy.ops.agama.organic_guide(selected=True) == {"FINISHED"}
assert json.loads(state.guide.as_string())["parts"][0]["id"] == "tendril"
assert bpy.ops.agama.organic_build() == {"FINISHED"}
counts = [
    len(group)
    for group in (
        bpy.data.objects,
        bpy.data.meshes,
        bpy.data.armatures,
        bpy.data.collections,
    )
]
with patch.object(rigging, "retopology", side_effect=ValueError("Projection failure")):
    try:
        rigging.build(ctx, studies["figure"])
    except ValueError:
        pass
    else:
        raise AssertionError("Expected rollback")
assert counts == [
    len(group)
    for group in (
        bpy.data.objects,
        bpy.data.meshes,
        bpy.data.armatures,
        bpy.data.collections,
    )
]
assert ctx.active_object == obj and set(ctx.selected_objects) == {obj}
# Present actual evaluated cages using the extension's orthographic diagnostic rasterizer.
raster = importlib.import_module(pkg + "raster")
tiles = []
directions = [(1, 2, 0.4), (1.6, 0.75, 0.28), (0.34, 2, 0.15), (1.0, 1.2, 1.45)]
for (collection, _), direction in zip(builds.values(), directions):
    triangles = []
    for obj in collection.objects:
        if obj.get("organic_kind") not in ("web", "cage"):
            continue
        mesh = obj.evaluated_get(ctx.evaluated_depsgraph_get()).data
        mesh.calc_loop_triangles()
        triangles.extend(
            [
                [tuple(mesh.vertices[i].co) for i in face.vertices]
                for face in mesh.loop_triangles
            ]
        )
    with patch.object(raster, "SIDE", 240):
        pixels, _ = raster.project(
            np.asarray(triangles), None, direction, False, time.monotonic() + 30
        )
    tiles.append(
        np.frombuffer(base64.b64decode(pixels), dtype=np.uint8).reshape(240, 240, 3)
    )
sheet = np.concatenate(tiles, axis=1)[::-1] / 255.0
image = bpy.data.images.new(
    "Organic study contact sheet", width=960, height=240, alpha=True
)
rgba = np.ones((240, 960, 4), dtype=np.float32)
rgba[:, :, :3] = sheet
image.pixels.foreach_set(rgba.ravel())
image.filepath_raw = str(Path("organic-studies.png").resolve())
image.file_format = "PNG"
image.save()

scene = bpy.data.scenes.new("Organic glider study")
scene.collection.children.link(glider)
bpy.data.libraries.write(
    str(Path("organic-glider.blend").resolve()), {scene}, compress=True
)
Path("organic-benchmark.json").write_text(
    json.dumps(report, indent=2), encoding="utf-8"
)
bpy.ops.wm.open_mainfile(
    filepath=str(Path("organic-glider.blend").resolve()), load_ui=False
)
assert next(
    obj for obj in bpy.context.scene.objects if obj.type == "ARMATURE"
).data.bones.get("leading.1")
assert any(obj.get("organic_kind") == "web" for obj in bpy.context.scene.objects)
print("Organic benchmarks:", report)
