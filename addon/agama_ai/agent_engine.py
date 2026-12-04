"""Incremental, main-thread transactions on an explicitly scoped Agama asset."""

import hashlib
import json
import math
import time

import bpy
from mathutils import Vector
from mathutils.kdtree import KDTree

from . import agent_contract as ac
from .contract import PlanError, require
from .modeling import HANDLERS, Job
from .inspector import geometry_health
from .mesh_quality import check_contacts, clean_mesh, fit_mirror
from .organic_surface import loft_command
from . import quality

MEMORY_BYTES = 64 * 1024 * 1024
BASE_CORNERS = 4096


def root_for(scene, asset):
    matches = [c for c in scene.collection.children_recursive if c.get("agama_job") == asset]
    require(len(matches) <= 1, "Ambiguous asset collection")
    return matches[0] if matches else None


def owned(scene, root):
    objects = {}
    if root is None:
        return objects
    require(root.is_editable and len(root.all_objects) <= ac.MAX_PARTS, "Unsupported or oversized asset")
    collections = {root, *root.children_recursive}
    for obj in root.all_objects:
        key = obj.get("agama_id")
        ac.wire.identifier(key)
        require(key not in objects and obj.get("agama_job") == root["agama_job"], "Foreign or duplicate part")
        require(
            obj.is_editable
            and len(obj.users_scene) == 1
            and obj.users_scene[0] == scene
            and len(obj.users_collection) == 1
            and obj.users_collection[0] in collections,
            "Shared or linked part",
        )
        require(
            obj.type in ("MESH", "CURVE")
            and not obj.parent
            and not obj.children
            and not obj.constraints
            and not obj.animation_data
            and not obj.data.animation_data
            and not obj.data.shape_keys
            and not obj.instance_collection
            and obj.instance_type == "NONE",
            "Unsupported part dependencies",
        )
        objects[key] = obj
    return objects


def units(obj):
    """Conservative admission model for bounded editable data, copies and modifier work."""
    data = obj.data
    require(len(obj.modifiers) <= 1 and len(data.materials) <= 8, "Unsupported modifier or material stack")
    if obj.type == "CURVE":
        require(
            not obj.modifiers
            and not data.bevel_object
            and not data.taper_object
            and data.bevel_mode == "ROUND"
            and data.bevel_resolution <= 3
            and len(data.splines) == 1,
            "Unsupported curve evaluation",
        )
        spline = data.splines[0]
        require(spline.type == "POLY" and 2 <= len(spline.points) <= 48, "Unsupported curve spline")
        return len(spline.points) * 64 * 512
    n = len(data.loops)
    require(
        n <= BASE_CORNERS
        and len(data.vertices) <= 2048
        and len(data.edges) <= 4096
        and len(data.attributes) <= 32,
        "Editable mesh budget exceeded",
    )
    factor = 1
    for mod in obj.modifiers:
        if mod.type == "BEVEL":
            require(mod.segments <= 3, "Bevel segment budget exceeded")
            factor = 32
        elif mod.type == "SUBSURF":
            require(max(mod.levels, mod.render_levels) <= 2, "Subdivision budget exceeded")
            factor = 32
        elif mod.type in ("SOLIDIFY", "MIRROR"):
            require(mod.type != "MIRROR" or not mod.mirror_object, "External mirror reference")
            factor = 8
        elif mod.type == "DECIMATE":
            require(mod.decimate_type == "COLLAPSE", "Unsupported decimation method")
        else:
            raise PlanError("resource_limit", "Unsupported modifier")
    return (len(data.vertices) + len(data.edges) + n * (len(data.attributes) + factor)) * 256


def check_reflections(rows, clouds):
    """Compare centered vertex samples in both directions for potential X partners."""
    trees = {}

    def samples_fit(source, target):
        if target not in trees:
            tree = KDTree(len(clouds[target]))
            for index, co in enumerate(clouds[target]):
                tree.insert(co, index)
            tree.balance()
            trees[target] = tree
        points = clouds[source]
        stride = max(1, math.ceil(len(points) / 256))
        return all(trees[target].find((-x, y, z))[2] <= 0.02 for x, y, z in points[::stride])

    for i, left in enumerate(rows):
        for right in rows[i + 1 :]:
            reflected = [-left["center"][0], *left["center"][1:]]
            if any(abs(a - b) > 0.02 for a, b in zip(reflected, right["center"])) or any(
                abs(a - b) > 0.02 for a, b in zip(left["size"], right["size"])
            ):
                continue
            a, b = left["id"], right["id"]
            if samples_fit(a, b) and samples_fit(b, a):
                left["mirror_matches"].append(b)
                right["mirror_matches"].append(a)


def inspect_asset(context, asset):
    root = root_for(context.scene, asset)
    objects = owned(context.scene, root)
    require(sum(units(o) for o in objects.values()) <= MEMORY_BYTES, "Geometry working-set budget exceeded")
    graph = context.evaluated_depsgraph_get()
    rows, stamps = [], []
    clouds = {}
    surfaces = {}
    total_triangles = total_vertices = 0
    for key, obj in sorted(objects.items()):
        evaluated = obj.evaluated_get(graph)
        mesh = evaluated.to_mesh()
        try:
            require(
                mesh is not None
                and 0 < len(mesh.vertices) <= ac.MAX_TRIANGLES * 3
                and len(mesh.loops) <= ac.MAX_TRIANGLES * 3,
                "Evaluated mesh budget exceeded",
            )
            mesh.calc_loop_triangles()
            require(len(mesh.loop_triangles) > 0, "No evaluated triangles")
            total_triangles += len(mesh.loop_triangles)
            total_vertices += len(mesh.vertices)
            require(
                total_triangles <= ac.MAX_TRIANGLES and total_vertices <= ac.MAX_TRIANGLES * 3,
                "Evaluated asset budget exceeded",
            )
            health = dict.fromkeys(quality.HEALTH, 0)
            profile = "other"
            if obj.type == "MESH":
                if len(obj.data.vertices) in (8, 32):
                    profile = quality.primitive_profile([tuple(v.co) for v in obj.data.vertices],
                                                        [len(p.vertices) for p in obj.data.polygons])
                report = geometry_health(obj.data)
                require(report["finite_coordinates"], "Non-finite base coordinates")
                health.update({k: report[k] for k in quality.HEALTH if k in report})
                health["non_manifold_interior"] = report["non_manifold_edges"] - report["boundary_edges"]
            coords = [tuple(evaluated.matrix_world @ v.co) for v in mesh.vertices]
            require(all(math.isfinite(x) for v in coords for x in v), "Invalid evaluated coordinates")
            low = [min(v[i] for v in coords) for i in range(3)]
            high = [max(v[i] for v in coords) for i in range(3)]
            center = [(a + b) / 2 for a, b in zip(low, high)]
            surfaces[key] = (coords, [tuple(t.vertices) for t in mesh.loop_triangles])
            clouds[key] = [tuple(a - b for a, b in zip(v, center)) for v in coords]
            rows.append(
                {
                    "id": key,
                    "kind": obj.type,
                    "size": [b - a for a, b in zip(low, high)],
                    "center": center,
                    "mirror_matches": [],
                    "health": health, "contacts": [], "unchecked_contacts": [], "primitive_profile": profile,
                    "location": list(obj.location),
                    "rotation": list(map(math.degrees, obj.rotation_euler)),
                    "scale": list(obj.scale),
                    "triangles": len(mesh.loop_triangles),
                    "modified": bool(obj.modifiers),
                    "base_vertices": len(obj.data.vertices)
                    if obj.type == "MESH"
                    else len(obj.data.splines[0].points),
                    "base_faces": len(obj.data.polygons) if obj.type == "MESH" else 0,
                    "face_normals": [[round(x, 4) for x in p.normal] for p in obj.data.polygons[:6]]
                    if obj.type == "MESH"
                    else [],
                }
            )
            # Local-only guard also detects replacement and topology edits with unchanged bounds.
            footprint = hashlib.sha256(
                repr((coords, [tuple(t.vertices) for t in mesh.loop_triangles])).encode()
            )
            stamps.append(
                (
                    obj.session_uid,
                    obj.data.session_uid,
                    footprint.hexdigest(),
                    [m.session_uid if m else None for m in obj.data.materials],
                )
            )
        finally:
            evaluated.to_mesh_clear()
    check_reflections(rows, clouds)
    check_contacts(rows, surfaces)
    ac.observations(rows)
    stamp = hashlib.sha256(repr((root.session_uid if root else None, rows, stamps)).encode()).hexdigest()
    return rows, stamp


def drop_data(data):
    if data.users == 0:
        group = bpy.data.meshes if isinstance(data, bpy.types.Mesh) else bpy.data.curves
        group.remove(data)


class Batch(Job):
    def __init__(self, asset, root, objects):
        self.id = asset
        self.original = dict(objects)
        self.objects = dict(objects)
        self.meshes, self.curves, self.materials = [], [], {}
        self.saved, self.replaced = {}, {}
        self.previous_finishes = set()
        self.new_root = root is None
        self.root = bpy.data.collections.new("Agama AI · " + asset[:8]) if self.new_root else root
        if self.new_root:
            self.root["agama_job"] = asset

    def prepare(self, key, copy_data):
        if key not in self.original:
            return
        obj = self.original[key]
        if key not in self.saved:
            self.saved[key] = (
                obj.location.copy(),
                obj.rotation_euler.copy(),
                obj.scale.copy(),
                len(obj.modifiers),
            )
        if copy_data and key not in self.replaced:
            old = obj.data
            obj.data = old.copy()
            self.replaced[key] = old

    def rollback(self):
        for key, (location, rotation, scale, count) in self.saved.items():
            obj = self.original[key]
            if key in self.replaced:
                working = obj.data
                obj.data = self.replaced[key]
                drop_data(working)
            while len(obj.modifiers) > count:
                obj.modifiers.remove(obj.modifiers[-1])
            obj.location, obj.rotation_euler, obj.scale = location, rotation, scale
        for key, obj in self.objects.items():
            if key not in self.original:
                bpy.data.objects.remove(obj, do_unlink=True)
        for data in self.meshes + self.curves:
            drop_data(data)
        for material in self.materials.values():
            bpy.data.materials.remove(material)
        if self.new_root:
            bpy.data.collections.remove(self.root)


def curve_create(job, id, points, radius):
    data = bpy.data.curves.new(id.title(), "CURVE")
    job.curves.append(data)
    data.dimensions = "3D"
    data.bevel_depth, data.bevel_resolution, data.use_fill_caps = radius, 2, True
    spline = data.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for control, co in zip(spline.points, points):
        control.co = (*co, 1)
    obj = bpy.data.objects.new(id.title(), data)
    job.objects[id] = obj
    obj["agama_id"], obj["agama_job"] = id, job.id
    job.root.objects.link(obj)


def set_point(job, object, index, position):
    points = job.objects[object].data.splines[0].points
    require(index < len(points), "Control index exceeds current curve")
    for neighbor in (index - 1, index + 1):
        if 0 <= neighbor < len(points):
            require((points[neighbor].co.to_3d() - Vector(position)).length > 1e-6, "Coincident curve controls")
    points[index].co = (*position, 1)


def offset_vertex(job, object, vertex, offset):
    mesh = job.objects[object].data
    require(vertex < len(mesh.vertices), "Vertex exceeds current mesh", "invalid_vertex")
    mesh.vertices[vertex].co += Vector(offset)
    mesh.update()


def solidify(job, object, thickness):
    job.objects[object].modifiers.new("Solidify", "SOLIDIFY").thickness = thickness


def decimate(job, object, ratio):
    modifier = job.objects[object].modifiers.new("Triangle budget", "DECIMATE")
    modifier.ratio = ratio
    modifier.use_collapse_triangulate = True


def tint(job, object, color):
    job.previous_finishes.update(
        m for m in job.objects[object].data.materials if m and m.get("agama_job") == job.id
    )
    key = str(len(job.materials))
    HANDLERS["material.create"](job, key, color, 0, 0.45)
    job.materials[key].name = object.title() + " Finish"
    job.materials[key]["agama_job"] = job.id
    HANDLERS["material.assign"](job, object, key)


def measure(job, object):
    # The mandatory post-batch inspector collects evaluated measurements for this part.
    require(object in job.objects, "Cannot measure a foreign part")


ENGINE = {k: v for k, v in HANDLERS.items() if k in ac.TOOLS}
ENGINE.update(
    {
        "organic.loft": loft_command,
        "curve.create": curve_create,
        "curve.set_point": set_point,
        "mesh.offset_vertex": offset_vertex,
        "mesh.clean": clean_mesh,
        "object.measure": measure,
        "mesh.fit_mirror": fit_mirror,
        "modifier.solidify": solidify,
        "modifier.decimate": decimate,
        "material.tint": tint,
    }
)


def apply_batch(context, asset, task, revision, decision, expected_stamp, *, targets=None, audit=None, visual=None, triangle_budget=None):
    root = root_for(context.scene, asset)
    rows, stamp = inspect_asset(context, asset)
    digest = hashlib.sha256(json.dumps(decision, sort_keys=True).encode()).hexdigest()
    if root and "agama_checkpoint" in root:
        last_task, last_revision, last_digest, last_stamp = json.loads(root["agama_checkpoint"])
        if (task, revision, digest) == (last_task, last_revision, last_digest):
            require(stamp == last_stamp, "Asset changed since this checkpoint")
            return rows, stamp, None
        require(last_task != task or revision > last_revision, "Conflicting checkpoint revision")
    require(stamp == expected_stamp, "Asset changed while the planner was working", "stale_checkpoint")
    ac.validate_decision(decision, rows)
    goals = targets if targets is not None else decision["targets"]
    for cmd in decision["commands"]:
        if cmd["tool"] == "mesh.fit_mirror":
            args = cmd["args"]
            require(
                any(t["id"] == args["object"] and t["mirror_of"] == args["source"] for t in goals),
                "Mirror fit requires a declared reference partner",
            )
    before_ids = {row["id"] for row in rows}
    baseline = quality.assess(goals, rows, triangle_budget)
    visual_before = visual(context, asset) if visual and rows else {}
    if audit is not None:
        audit.update(before=baseline, visual_before=visual_before)
    objects = owned(context.scene, root)
    job = Batch(asset, root, objects)
    step = 0
    started = time.monotonic()
    try:
        for step, cmd in enumerate(decision["commands"]):
            tool, args = cmd["tool"], cmd["args"]
            job.prepare(
                args.get("object"), tool.startswith("mesh.") or tool in ("material.tint", "curve.set_point")
            )
            if tool == "mesh.fit_mirror":
                context.view_layer.update()
            ENGINE[tool](job, **args)
            require(
                sum(units(o) for o in job.objects.values()) <= MEMORY_BYTES,
                "Geometry working-set budget exceeded",
            )
            require(time.monotonic() - started <= 5, "Tool batch time limit exceeded")
        if job.new_root:
            context.scene.collection.children.link(job.root)
        context.view_layer.update()
        rows, stamp = inspect_asset(context, asset)
        candidate = quality.assess(goals, rows, triangle_budget)
        visual_after = visual(context, asset) if visual else {}
        rejection = quality.compare(
            baseline, candidate, before_ids, decision["stage"], visual_before, visual_after
        )
        if audit is not None:
            audit.update(
                before=baseline, candidate=candidate, visual_before=visual_before, visual_after=visual_after
            )
        require(not rejection, rejection or "Quality regression", "quality_rejected")
        require(time.monotonic() - started <= 5, "Checkpoint time limit exceeded")
        job.root["agama_checkpoint"] = json.dumps([task, revision, digest, stamp])
    except Exception as exc:
        job.rollback()
        context.view_layer.update()
        restored, restored_stamp = inspect_asset(context, asset)
        require(restored_stamp == expected_stamp, "Checkpoint restoration could not be verified")
        message = str(exc) if isinstance(exc, PlanError) else "Blender tool failed"
        if audit is not None:
            audit.update(accepted=False, reason=message, retained=baseline, retained_visual=visual_before)
        return restored, restored_stamp, f"Step {step} {decision['commands'][step]['tool']}: {message}"[:200]
    for old in set(job.replaced.values()):
        drop_data(old)
    for mat in job.previous_finishes.union(job.materials.values()):
        if not mat.users:
            bpy.data.materials.remove(mat)
    if audit is not None:
        audit.update(
            accepted=True, reason=decision["reason"], retained=candidate, retained_visual=visual_after
        )
    return rows, stamp, None
