"""Pack a unique UV atlas and project real high-surface PBR samples into it."""

import math

import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

from .game_checks import atlas_metrics, require_atlas
from .game_mesh import select, triangles
from .quality import compare


def inspect_uv(mesh, side, density, stack_groups=None):
    mesh.calc_loop_triangles()
    layer = mesh.uv_layers.active
    if layer is None:
        raise ValueError("Missing UV layer")
    charts = [[tuple(layer.data[i].uv) for i in t.loops] for t in mesh.loop_triangles]
    tags = [stack_groups[t.polygon_index] for t in mesh.loop_triangles] if stack_groups else None
    return atlas_metrics(charts, [t.area for t in mesh.loop_triangles], side, density, tags)


def unwrap(obj, side, density, attempts):
    select([obj])
    obj.data.uv_layers.new(name="UVMap")
    bpy.ops.object.mode_set(mode="EDIT")
    try:
        bpy.ops.mesh.select_all(action="SELECT")
        bpy.ops.uv.smart_project(angle_limit=math.radians(65), island_margin=0.0)
        bpy.ops.uv.select_all(action="SELECT")
        bpy.ops.uv.average_islands_scale()
        bpy.ops.uv.pack_islands(rotate=True, margin_method="FRACTION", margin=2 / side, shape_method="AABB")
    finally:
        bpy.ops.object.mode_set(mode="OBJECT")
    metrics = inspect_uv(obj.data, side, density)
    attempts.append({"packing": "bounding boxes", "measurements": metrics})

    def residuals(result):
        return {
            f"atlas/{k}": result[k] for k in ("invalid_uv_triangles", "overlapping_pairs", "below_density")
        }

    if any(residuals(metrics).values()):
        saved = [tuple(u.uv) for u in obj.data.uv_layers.active.data]
        bpy.ops.object.mode_set(mode="EDIT")
        try:
            bpy.ops.uv.pack_islands(
                rotate=True, margin_method="FRACTION", margin=2 / side, shape_method="CONCAVE"
            )
        finally:
            bpy.ops.object.mode_set(mode="OBJECT")
        candidate = inspect_uv(obj.data, side, density)
        rejection = compare(residuals(metrics), residuals(candidate), {"atlas"}, "repair", {}, {})
        attempts.append({"packing": "concave outlines", "measurements": candidate, "rejection": rejection})
        if rejection:
            obj.data.uv_layers.active.data.foreach_set("uv", [v for uv in saved for v in uv])
        else:
            metrics = candidate
    require_atlas(metrics)
    return metrics


def pixels(uv, side):
    points = np.asarray(uv) * side
    a, b, c = points
    lo = np.maximum(0, np.ceil(points.min(axis=0) - 0.5).astype(int))
    hi = np.minimum(side - 1, np.floor(points.max(axis=0) - 0.5).astype(int))
    u, v = b - a, c - a
    det = u[0] * v[1] - u[1] * v[0]
    for y in range(lo[1], hi[1] + 1):
        x = np.arange(lo[0], hi[0] + 1)
        px, py = x + 0.5 - a[0], y + 0.5 - a[1]
        w1, w2 = (px * v[1] - py * v[0]) / det, (u[0] * py - u[1] * px) / det
        valid = (w1 >= -1e-7) & (w2 >= -1e-7) & (w1 + w2 <= 1.0000001)
        for xx, i, j in zip(x[valid], w1[valid], w2[valid]):
            yield y, xx, float(i), float(j)


def pad(images, mask):
    for _ in range(2):
        filled = mask.copy()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            target = (
                slice(max(dy, 0), mask.shape[0] + min(dy, 0)),
                slice(max(dx, 0), mask.shape[1] + min(dx, 0)),
            )
            source = (
                slice(max(-dy, 0), mask.shape[0] - max(dy, 0)),
                slice(max(-dx, 0), mask.shape[1] - max(dx, 0)),
            )
            take = mask[source] & ~filled[target]
            for img in images:
                img[target][take] = img[source][take]
            filled[target] |= take
        mask = filled


def make_material(name, arrays, folder):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = nodes.get("Principled BSDF")
    textures = []
    for key, rgb in arrays.items():
        side = len(rgb)
        img = bpy.data.images.new(name + "_" + key, width=side, height=side, alpha=False)
        img.colorspace_settings.name = "sRGB" if key == "BaseColor" else "Non-Color"
        # Blender's byte image pixel API takes encoded values for non-float buffers.
        if key == "BaseColor":
            rgb = np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * np.maximum(rgb, 0) ** (1 / 2.4) - 0.055)
        rgba = np.ones((side, side, 4), np.float32)
        rgba[:, :, :3] = np.clip(rgb, 0, 1)
        img.pixels.foreach_set(rgba.ravel())
        img.filepath_raw = str(folder / (img.name + ".png"))
        img.file_format = "PNG"
        img.save()
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = img
        textures.append(tex.outputs["Color"])
    links.new(textures[0], shader.inputs["Base Color"])
    normal = nodes.new("ShaderNodeNormalMap")
    links.new(textures[1], normal.inputs["Color"])
    links.new(normal.outputs["Normal"], shader.inputs["Normal"])
    split = nodes.new("ShaderNodeSeparateColor")
    links.new(textures[2], split.inputs["Color"])
    links.new(split.outputs["Green"], shader.inputs["Roughness"])
    links.new(split.outputs["Blue"], shader.inputs["Metallic"])
    group = bpy.data.node_groups.get("glTF Material Output")
    if not group:
        group = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
        group.interface.new_socket(name="Occlusion", in_out="INPUT", socket_type="NodeSocketFloat")
    ao = nodes.new("ShaderNodeGroup")
    ao.node_tree = group
    links.new(split.outputs["Red"], ao.inputs["Occlusion"])
    return mat


def bake(low, highs, side, folder, profile):
    mesh = low.data
    mesh.calc_tangents(uvmap=mesh.uv_layers.active.name)
    mesh.calc_loop_triangles()
    sources, all_points, all_faces = [], [], []
    for obj in highs:
        data = obj.data
        coords = [v.co.copy() for v in data.vertices]
        faces = triangles(data)
        off = len(all_points)
        all_faces.extend([i + off for i in face] for face in faces)
        all_points.extend(coords)
        normals = [[data.corner_normals[i].vector.copy() for i in t.loops] for t in data.loop_triangles]
        finishes = [tuple(data.materials[t.material_index]["agama_pbr"]) for t in data.loop_triangles]
        sources.append(
            (BVHTree.FromPolygons(coords, faces, all_triangles=True), coords, faces, normals, finishes)
        )
    scene = BVHTree.FromPolygons(all_points, all_faces, all_triangles=True)
    radius = max(low.dimensions) * 0.25
    eps = max(radius * 1e-5, 1e-8)
    rays = []
    for i in range(12):
        r, phi = math.sqrt((i + 0.5) / 12), i * 2.39996323
        rays.append((r * math.cos(phi), r * math.sin(phi), math.sqrt(1 - r * r)))
    arrays = {k: np.zeros((side, side, 3), np.float32) for k in ("BaseColor", "Normal", "ORM")}
    arrays["Normal"][:] = (0.5, 0.5, 1)
    mask = np.zeros((side, side), bool)
    sampled = [0] * len(highs)
    uv = mesh.uv_layers.active.data
    part_ids = mesh.attributes["agama_part"].data
    for t in mesh.loop_triangles:
        part = part_ids[t.polygon_index].value
        tree, coords, faces, normals, finishes = sources[part]
        a, b, c = [mesh.vertices[i].co for i in t.vertices]
        low_n = t.normal.copy()
        loops = [mesh.loops[i] for i in t.loops]
        for y, x, s, u in pixels([tuple(uv[i].uv) for i in t.loops], side):
            if mask[y, x]:
                continue
            position = a + (b - a) * s + (c - a) * u
            hit, gn, idx, _ = tree.find_nearest(position)
            if hit is None:
                raise ValueError("High surface projection failed")
            va, vb, vc = [coords[i] for i in faces[idx]]
            e1, e2 = vb - va, vc - va
            cross = e1.cross(e2)
            den = cross.length_squared
            if den <= 1e-28:
                raise ValueError("Degenerate high surface")
            d = hit - va
            v = d.cross(e2).dot(cross) / den
            w = e1.cross(d).dot(cross) / den
            n0, n1, n2 = normals[idx]
            n = (n0 * (1 - v - w) + n1 * v + n2 * w).normalized()
            tangent = (
                loops[0].tangent * (1 - s - u) + loops[1].tangent * s + loops[2].tangent * u
            ).normalized()
            bitangent = low_n.cross(tangent) * loops[0].bitangent_sign
            arrays["Normal"][y, x] = (
                (n.dot(tangent) + 1) / 2,
                (n.dot(bitangent) + 1) / 2,
                (n.dot(low_n) + 1) / 2,
            )
            ortho = gn.orthogonal().normalized()
            other = gn.cross(ortho)
            origin = hit + gn * eps
            visible = sum(
                scene.ray_cast(origin, ortho * rx + other * ry + gn * rz, radius)[2] is None
                for rx, ry, rz in rays
            )
            red, green, blue, metal, rough = finishes[idx]
            arrays["BaseColor"][y, x] = red, green, blue
            arrays["ORM"][y, x] = visible / len(rays), rough, metal
            mask[y, x] = True
            sampled[part] += 1
    if not all(sampled):
        raise ValueError("Some components have no covered texels. Increase texture resolution")
    stats = {
        "covered_texels": int(mask.sum()),
        "per_part_texels": sampled,
        "ao_rays_per_texel": len(rays),
        "ao_min": float(arrays["ORM"][:, :, 0][mask].min()),
        "ao_max": float(arrays["ORM"][:, :, 0][mask].max()),
        "normal_z_min": float(2 * arrays["Normal"][:, :, 2][mask].min() - 1),
    }
    pad(arrays.values(), mask)
    low.data.materials.append(make_material(low.name, arrays, folder))
    rgba = np.ones((side, side, 4), np.float32)
    if profile == "UNITY":
        suffix = "UnityMask"
        orm = arrays["ORM"]
        rgba[:, :, 0], rgba[:, :, 1], rgba[:, :, 3] = orm[:, :, 2], orm[:, :, 0], 1 - orm[:, :, 1]
    else:
        suffix = "NormalDX"
        rgba[:, :, :3] = arrays["Normal"]
        rgba[:, :, 1] = 1 - rgba[:, :, 1]
    extra = bpy.data.images.new(low.name + "_" + suffix, width=side, height=side, alpha=True, is_data=True)
    extra.alpha_mode = "CHANNEL_PACKED"
    extra.pixels.foreach_set(rgba.ravel())
    extra.filepath_raw = str(folder / (extra.name + ".png"))
    extra.file_format = "PNG"
    extra.save()
    bpy.data.images.remove(extra)
    mesh.free_tangents()
    return stats
