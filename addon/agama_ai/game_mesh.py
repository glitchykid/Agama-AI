"""Editable working meshes, planar box reconstruction and measured simplification."""

from itertools import product
import math

import bmesh
import bpy
from mathutils import Vector
from mathutils.bvhtree import BVHTree

from .game_checks import triangle_limits
from .inspector import geometry_health
from .quality import compare, MAX_REPAIRS

BOX_FACES = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]


def obj_from(name, vertices, faces):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    if mesh.validate():
        raise ValueError(f"Invalid mesh data for {name}")
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def select(objects):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.hide_set(False)
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[-1]


def triangles(mesh):
    mesh.calc_loop_triangles()
    return [tuple(t.vertices) for t in mesh.loop_triangles]


def bounds(coords):
    axes = list(zip(*coords))
    return [min(a) for a in axes], [max(a) for a in axes]


def box_surface(mesh, vertices):
    """Reconstruct six quads only on a closed axis-aligned rectangular shell."""
    if len(mesh.polygons) <= 6:
        return None
    low, high = bounds(vertices)
    span = [b - a for a, b in zip(low, high)]
    if min(span) <= 1e-7:
        return None
    eps = min(span) * 1e-5
    areas = [0.0] * 6
    for p in mesh.polygons:
        for axis, side in product(range(3), range(2)):
            limit = (low, high)[side][axis]
            if all(abs(vertices[v][axis] - limit) <= eps for v in p.vertices):
                areas[2 * axis + side] += p.area
                break
        else:
            return None
    for i, area in enumerate(areas):
        axis = i // 2
        target = span[(axis + 1) % 3] * span[(axis + 2) % 3]
        if abs(area - target) > target * 1e-4:
            return None
    if geometry_health(mesh)["non_manifold_edges"]:
        return None
    return list(product(*zip(low, high))), BOX_FACES


def decimate(vertices, faces, ratio):
    obj = obj_from("Reduction candidate", vertices, faces)
    try:
        mod = obj.modifiers.new("Triangle budget", "DECIMATE")
        mod.ratio = max(0.001, min(1.0, ratio))
        mod.use_collapse_triangulate = True
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        try:
            return [tuple(v.co) for v in mesh.vertices], triangles(mesh)
        finally:
            evaluated.to_mesh_clear()
    finally:
        mesh = obj.data
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.meshes.remove(mesh)


def planar_patches(mesh, base):
    """Remove coplanar interior edges while retaining creases and material boundaries."""
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bmesh.ops.dissolve_limit(
            bm,
            angle_limit=1e-5,
            verts=list(bm.verts),
            edges=list(bm.edges),
            delimit={"MATERIAL", "SHARP", "NORMAL"},
        )
        # Tangent-space baking and interchange use triangles or quads.
        ngons = [f for f in bm.faces if len(f.verts) > 4]
        if ngons:
            bmesh.ops.triangulate(bm, faces=ngons)
        if not bm.faces or sum(len(f.verts) - 2 for f in bm.faces) >= len(base[1]):
            return None
        bm.verts.index_update()
        candidate = ([tuple(v.co) for v in bm.verts], [[v.index for v in f.verts] for f in bm.faces])
        if shape_error(base, candidate) <= 1e-5:
            return candidate
        return None
    finally:
        bm.free()


def probes(vertices, faces):
    stride = max(1, math.ceil(len(vertices) / 512))
    yield from vertices[::stride]
    for face in faces[:: max(1, math.ceil(len(faces) / 512))]:
        yield sum((Vector(vertices[i]) for i in face), Vector()) / len(face)


def shape_error(a, b):
    distances = []
    for src, dst in ((a, b), (b, a)):
        tree = BVHTree.FromPolygons(*dst)
        for point in probes(*src):
            nearest = tree.find_nearest(point)
            if nearest[0] is None:
                raise ValueError("Empty projection surface")
            distances.append(nearest[3])
    lower, upper = bounds(a[0])
    return max(distances) / max((Vector(upper) - Vector(lower)).length, 1e-9)


def low_parts(highs, budget, tolerance, history):
    parts = []
    for obj in highs:
        vertices = [tuple(v.co) for v in obj.data.vertices]
        faces = triangles(obj.data)
        base = (vertices, faces)
        rebuilt = box_surface(obj.data, vertices)
        method = "six planar quads"
        if rebuilt is None:
            rebuilt = planar_patches(obj.data, base)
            method = "coplanar patch reconstruction" if rebuilt else "evaluated source"
        parts.append((obj.name, base, rebuilt or base, method))
    caps = triangle_limits([sum(len(p) - 2 for p in working[1]) for _, _, working, _ in parts], budget)
    results = []
    for (name, base, best, method), cap in zip(parts, caps):
        count = sum(len(p) - 2 for p in best[1])
        record = {"part": name, "method": method, "cap": cap, "high_triangles": len(base[1]), "attempts": []}
        history.append(record)
        error = shape_error(base, best) if best is not base else 0
        for attempt in range(MAX_REPAIRS):
            if count <= cap:
                break
            candidate = decimate(*best, min(0.99, cap / count) * (1 - 0.04 * attempt))
            if not candidate[1]:
                raise ValueError(f"{name}: simplification removed the part")
            new_count = len(candidate[1])
            deviation = shape_error(base, candidate)
            before = {"asset/triangles": max(0, count - cap)}
            after = {
                "asset/triangles": max(0, new_count - cap),
                "asset/surface_error": max(0.0, deviation - tolerance),
            }
            rejection = compare(before, after, {"asset"}, "repair", {}, {})
            record["attempts"].append(
                {
                    "before": before,
                    "candidate": after,
                    "triangles": new_count,
                    "relative_surface_error": deviation,
                    "rejection": rejection,
                }
            )
            if rejection is None:
                best, count, error = candidate, new_count, deviation
                record["method"] += " + collapse simplification"
        if count > cap or error > tolerance:
            raise ValueError(f"{name}: cannot meet {cap} triangles within {tolerance:.1%} shape tolerance")
        record.update(triangles=count, relative_surface_error=error)
        results.append(best)
    return results


def combine(name, parts):
    vertices, faces, ids = [], [], []
    for i, (coords, polygons) in enumerate(parts):
        offset = len(vertices)
        vertices.extend(coords)
        for polygon in polygons:
            faces.append([offset + j for j in polygon])
            ids.append(i)
    obj = obj_from(name, vertices, faces)
    attr = obj.data.attributes.new("agama_part", "INT", "FACE")
    attr.data.foreach_set("value", ids)
    return obj


def collider(name, coords):
    bm = bmesh.new()
    try:
        for v in coords:
            bm.verts.new(v)
        hull = bmesh.ops.convex_hull(bm, input=list(bm.verts), use_existing_faces=False)
        unused = [v for v in hull["geom_interior"] + hull["geom_unused"] if isinstance(v, bmesh.types.BMVert)]
        bmesh.ops.delete(bm, geom=list(set(unused)), context="VERTS")
        bm.verts.index_update()
        if abs(bm.calc_volume()) < 1e-12 or any(not e.is_manifold for e in bm.edges):
            raise ValueError("Convex collision needs a closed three-dimensional hull")
        if sum(len(f.verts) - 2 for f in bm.faces) > 255:
            lower, upper = bounds(coords)
            obj = obj_from(name, list(product(*zip(lower, upper))), BOX_FACES)
            obj["collision_method"] = "enclosing box"
            return obj
        return obj_from(name, [tuple(v.co) for v in bm.verts], [[v.index for v in f.verts] for f in bm.faces])
    finally:
        bm.free()
