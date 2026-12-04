"""Trusted standalone Blender worker. Input is a bounded numeric snapshot of the chosen asset."""

import json
import math
from pathlib import Path
import sys
import struct

import bpy
from mathutils import Vector
from mathutils.kdtree import KDTree

# Blender executes this file as a script inside the installed extension directory.
if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = Path(__file__).resolve().parent.name

from .game_bake import bake, inspect_uv, unwrap
from .game_checks import require_atlas
from .game_mesh import bounds, collider, combine, low_parts, obj_from, select, triangles
from .inspector import geometry_health


def stage(folder, message):
    tmp = folder / "progress.tmp"
    tmp.write_text(message, encoding="utf-8")
    tmp.replace(folder / "progress")


def source_parts(packet, pivot):
    out = []
    for part in packet:
        coords = [Vector(v) - pivot for v in part["vertices"]]
        obj = obj_from("High_" + part["id"], coords, part["faces"])
        for idx, values in enumerate(part["materials"]):
            mat = bpy.data.materials.new(f"{obj.name}_{idx}")
            mat["agama_pbr"] = values
            mat.diffuse_color = (*values[:3], 1)
            mat.use_nodes = True
            p = mat.node_tree.nodes.get("Principled BSDF")
            p.inputs["Base Color"].default_value = (*values[:3], 1)
            p.inputs["Metallic"].default_value = values[3]
            p.inputs["Roughness"].default_value = values[4]
            obj.data.materials.append(mat)
        obj.data.polygons.foreach_set("material_index", part["slots"])
        obj.data.polygons.foreach_set("use_smooth", [True] * len(part["faces"]))
        obj.data.normals_split_custom_set(part["normals"])
        if "source_uv" in part:
            if "stacks" in part:
                tags = obj.data.attributes.new("agama_uv_stack", "INT", "FACE")
                tags.data.foreach_set("value", part["stacks"])
            layer = obj.data.uv_layers.new(name="SourceUV")
            layer.data.foreach_set("uv", [c for uv in part["source_uv"] for c in uv])
        health = geometry_health(obj.data)
        if (
            not health["finite_coordinates"]
            or health["degenerate_faces"]
            or health["loose_vertices"]
            or health["inconsistent_winding_edges"]
            or health["non_manifold_edges"] > health["boundary_edges"]
        ):
            raise ValueError(f"{obj.name}: repair source topology before preparing the game asset")
        out.append(obj)
    return out


def export_file(path, objects, profile):
    select(objects)
    if path.suffix == ".fbx":
        forward, up = ("-Z", "Y") if profile == "UNITY" else ("X", "Z")
        result = bpy.ops.export_scene.fbx(
            filepath=str(path),
            use_selection=True,
            object_types={"MESH"},
            axis_forward=forward,
            axis_up=up,
            apply_unit_scale=True,
            apply_scale_options="FBX_SCALE_UNITS",
            use_tspace=True,
            bake_anim=False,
            path_mode="COPY",
            embed_textures=True,
            use_triangles=True,
        )
    else:
        result = bpy.ops.export_scene.gltf(
            filepath=str(path),
            use_selection=True,
            export_format="GLB" if path.suffix == ".glb" else "GLTF_SEPARATE",
            export_texcoords=True,
            export_normals=True,
            export_tangents=True,
            export_animations=False,
        )
    if result != {"FINISHED"} or not path.is_file() or not path.stat().st_size:
        raise ValueError(f"Failed to export {path.name}")


def signature(obj):
    coords = [tuple(obj.matrix_world @ v.co) for v in obj.data.vertices]
    return {
        "triangles": len(triangles(obj.data)),
        "bounds_m": bounds(coords),
        "vertices": coords,
        "pivot_m": list(obj.matrix_world.translation),
        "textured": bool(obj.data.uv_layers and obj.data.materials),
    }


def check_gltf(path):
    if path.suffix == ".glb":
        with path.open("rb") as src:
            magic, version, size, length, kind = struct.unpack("<4sIII4s", src.read(20))
            if (
                magic != b"glTF"
                or version != 2
                or size != path.stat().st_size
                or kind != b"JSON"
                or length > 16 * 1024**2
            ):
                raise ValueError("Invalid GLB header")
            doc = json.loads(src.read(length))
    else:
        doc = json.loads(path.read_text(encoding="utf-8"))
    for mesh in doc["meshes"]:
        for p in mesh["primitives"]:
            mat = doc["materials"][p["material"]]
            if (
                not {"TEXCOORD_0", "TANGENT", "NORMAL"} <= p["attributes"].keys()
                or not {"normalTexture", "occlusionTexture"} <= mat.keys()
                or not {"baseColorTexture", "metallicRoughnessTexture"} <= mat["pbrMetallicRoughness"].keys()
            ):
                raise ValueError(f"{path.name}: incomplete glTF PBR data")


def vertex_deviation(a, b):
    worst = 0.0
    for source, target in ((a, b), (b, a)):
        tree = KDTree(len(target))
        for index, point in enumerate(target):
            tree.insert(point, index)
        tree.balance()
        worst = max(worst, max(tree.find(point)[2] for point in source))
    return worst


def roundtrip(path, expected, options, root):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    if path.suffix == ".fbx":
        result = bpy.ops.import_scene.fbx(filepath=str(path), use_image_search=False)
    else:
        if any(obj["textured"] for obj in expected.values()):
            check_gltf(path)
        result = bpy.ops.import_scene.gltf(filepath=str(path))
    if result != {"FINISHED"}:
        raise ValueError(f"Import failed for {path.name}")
    objects = {o.name: o for o in bpy.context.scene.objects if o.type == "MESH"}
    if set(objects) != set(expected):
        raise ValueError(f"{path.name}: imported mesh names differ: {list(objects)}")
    evidence = {}
    for name, obj in objects.items():
        actual, goal = signature(obj), expected[name]
        if actual["triangles"] != goal["triangles"]:
            raise ValueError(f"{path.name}: triangle count changed on import")
        drift = vertex_deviation(actual.pop("vertices"), goal["vertices"])
        extent = (Vector(goal["bounds_m"][1]) - Vector(goal["bounds_m"][0])).length
        if drift > max(0.0002, extent * 0.0001):
            raise ValueError(f"{path.name}: vertex positions changed by {drift:.6f} metres")
        actual["max_vertex_drift_m"] = drift
        for lhs, rhs in zip((*actual["bounds_m"], actual["pivot_m"]), (*goal["bounds_m"], goal["pivot_m"])):
            if any(not math.isclose(a, b, abs_tol=2e-4, rel_tol=1e-4) for a, b in zip(lhs, rhs)):
                raise ValueError(f"{path.name}: scale, position or pivot changed: {lhs} vs {rhs}")
        evidence[name] = actual
        if goal["textured"]:
            if not actual["textured"]:
                raise ValueError(f"{path.name}: missing material or UVs")
            # Imports may carry unit conversion on the object. Evaluate density in metres.
            mesh = obj.data.copy()
            try:
                mesh.transform(obj.matrix_world)
                metrics = inspect_uv(mesh, options["side"], options["density"])
                require_atlas(metrics)
            finally:
                bpy.data.meshes.remove(mesh)
            mat = obj.data.materials[0]
            nodes = mat.node_tree.nodes
            shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
            if any(not shader.inputs[k].is_linked for k in ("Base Color", "Normal")):
                raise ValueError(f"{path.name}: base color or normal binding missing")
            images = [n.image for n in nodes if n.type == "TEX_IMAGE" and n.image]
            for im in images:
                location = Path(bpy.path.abspath(im.filepath)).resolve()
                if not im.packed_file and not (location.is_relative_to(root) and location.is_file()):
                    raise ValueError(f"{path.name}: imported image is outside the package")
                if tuple(im.size) != (options["side"], options["side"]):
                    raise ValueError(f"{path.name}: imported image dimensions changed")
            if len(images) < 2:
                raise ValueError(f"{path.name}: missing imported textures")
            actual.update(uv=metrics, images=[im.name for im in images])
    return evidence


def prepare(folder, packet, options, report):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    package = folder / "package"
    package.mkdir()
    maps = package / "maps"
    maps.mkdir()
    low, high = bounds([v for part in packet for v in part["vertices"]])
    pivot = (Vector(low) + Vector(high)) * 0.5
    if options["pivot"] == "BASE":
        pivot.z = low[2]
    elif options["pivot"] == "ORIGIN":
        pivot = Vector((0, 0, 0))
    highs = source_parts(packet, pivot)
    profile, side = options["profile"], options["side"]
    report.update(
        profile=profile,
        options=options,
        source_pivot_m=list(pivot),
        high_triangles=sum(len(triangles(o.data)) for o in highs),
        levels=[],
        engine_import="not tested",
        roundtrip={},
        source_parts=[p["id"] for p in packet],
        metres_per_source_unit=packet[0]["metres_per_unit"],
        source_transforms={p["id"]: p["source_matrix_world"] for p in packet},
    )
    levels = []
    report["source_uv"] = {}
    if options["source_uv"]:
        for obj, part in zip(highs, packet):
            check = inspect_uv(obj.data, side, 0, part.get("stacks"))
            report["source_uv"][part["id"]] = check
            require_atlas(check)
    budget = options["budget"]
    for i in range(1 + options["lods"]):
        name = "Prop_LOD" + str(i)
        stage(folder, "Preparing " + name)
        status = {"name": name, "triangle_budget": budget, "parts": []}
        report["levels"].append(status)
        parts = low_parts(highs, budget, options["tolerance"], status["parts"])
        obj = combine(name, parts)
        bpy.context.view_layer.update()
        if not obj.matrix_world.is_identity:
            raise ValueError(f"{name}: transforms were not applied")
        status["identity_transform"] = True
        status["triangles"] = len(triangles(obj.data))
        health = geometry_health(obj.data)
        status["topology"] = health
        if (
            not health["finite_coordinates"]
            or health["degenerate_faces"]
            or health["loose_vertices"]
            or health["inconsistent_winding_edges"]
            or health["non_manifold_edges"] > health["boundary_edges"]
        ):
            raise ValueError(f"{name}: simplified topology failed inspection")
        status["uv_attempts"] = []
        status["uv"] = unwrap(obj, side, options["density"], status["uv_attempts"])
        stage(folder, "Baking " + name)
        status["bake"] = bake(obj, highs, side, maps, profile)
        levels.append(obj)
        budget = math.floor(status["triangles"] * options["lod_ratio"])
    collisions = []
    if options["collision"]:
        for i, o in enumerate(highs):
            name = f"UCX_Prop_LOD0_{i:02d}" if profile == "UNREAL" else f"Collider_{i:02d}"
            collisions.append(collider(name, [v.co for v in o.data.vertices]))
    report["collision"] = {
        o.name: {"triangles": len(triangles(o.data)), "method": o.get("collision_method", "convex hull")}
        for o in collisions
    }
    bpy.context.view_layer.update()
    files = []
    for fmt in options["formats"]:
        dest = package / fmt.lower()
        dest.mkdir()
        attach = fmt == "FBX" and profile == "UNREAL"
        groups = [[obj] + (collisions if i == 0 and attach else []) for i, obj in enumerate(levels)]
        if collisions and not attach:
            groups.append(collisions)
        for group in groups:
            stem = group[0].name if group[0] in levels else "Collision"
            file = dest / (stem + "." + fmt.lower())
            stage(folder, "Exporting " + file.name)
            export_file(file, group, profile)
            files.append((file, {o.name: signature(o) for o in group}))
    for name, group in (("High Poly", highs), ("Game Meshes", levels), ("Collision", collisions)):
        if not group:
            continue
        collection = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(collection)
        for obj in group:
            for c in list(obj.users_collection):
                c.objects.unlink(obj)
            collection.objects.link(obj)
            obj.hide_render = obj != levels[0]
            obj.hide_set(obj != levels[0])
    select([levels[0]])
    bpy.ops.file.pack_all()
    for im in bpy.data.images:
        if im.packed_file:
            im.filepath = "//maps/" + Path(im.filepath).name
    bpy.ops.wm.save_as_mainfile(filepath=str(package / "Editable.blend"), relative_remap=False)
    # Relocate the package so dangling absolute references to the staging path cannot pass.
    moved = folder / "verification"
    package.rename(moved)
    for path, expected in files:
        stage(folder, "Verifying " + path.name)
        relative = path.relative_to(package)
        report["roundtrip"][relative.as_posix()] = roundtrip(moved / relative, expected, options, moved)
    bpy.ops.wm.open_mainfile(filepath=str(moved / "Editable.blend"), load_ui=False, use_scripts=False)
    if (
        not bpy.data.collections.get("High Poly")
        or not bpy.data.collections.get("Game Meshes")
        or not all(
            im.packed_file
            for im in bpy.data.images
            if im.users and im.type == "IMAGE" and im.source != "VIEWER"
        )
    ):
        raise ValueError("Editable master lost high/low geometry or packed images")
    report["editable_master"] = "reopened after relocation"
    moved.rename(package)
    report["status"] = "passed"
    (package / "GameReadyReport.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def main():
    folder = Path(sys.argv[-1]).resolve()
    report = {"version": 1, "status": "failed"}
    try:
        data = json.loads((folder / "input.json").read_text(encoding="utf-8"))
        prepare(folder, data["parts"], data["options"], report)
    except Exception as exc:
        report["error"] = str(exc)[:384]
        raise
    finally:
        (folder / "result.json").write_text(json.dumps(report, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()
