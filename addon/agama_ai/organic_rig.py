# SPDX-License-Identifier: GPL-3.0-or-later
"""Build a new, editable rest-space assembly in a job-owned collection."""

import json
import math
from uuid import uuid4

import bpy
from mathutils import Vector

from . import agent_contract as ac
from .contract import decode_json, fields, require
from .organic_design import LANDMARKS, MUSCLE_FIELDS, validate, variants
from .organic_surface import loft, retopology


def weights(part, station, segments):
    position = min(segments - 1, max(0, station - 0.5))
    index = math.floor(position)
    factor = position - index
    result = {f"{part}.{index}": 1 - factor}
    if factor:
        result[f"{part}.{index + 1}"] = factor
    return result


def membrane(a, b, name_a, name_b):
    rails = [[Vector(node[:3]) for node in p["nodes"]] for p in (a, b)]
    segments = len(rails[0]) - 1
    verts, faces, groups = [], [], []
    columns = 5
    for row in range(segments * 3 + 1):
        station = row / 3
        i = min(int(station), segments - 1)
        start, end = [r[i].lerp(r[i + 1], station - i) for r in rails]
        for col in range(columns):
            u = col / (columns - 1)
            axis = (rails[0][i + 1] - rails[0][i]).lerp(
                rails[1][i + 1] - rails[1][i], u
            )
            normal = (end - start).cross(axis)
            require(normal.length > 1e-5, "Collapsed membrane station")
            normal.normalize()
            center = start.lerp(end, u)
            mix = {
                k: v * gain
                for p, gain in [(name_a, 1 - u), (name_b, u)]
                for k, v in weights(p, station, segments).items()
                if v * gain > 0
            }
            for sign in (1, -1):
                verts.append(
                    center + normal * (0.008 * sign + 0.045 * math.sin(math.pi * u))
                )
                groups.append(mix)
    for row in range(segments * 3):
        for col in range(columns - 1):
            v = 2 * (row * columns + col)
            quad = (v, v + 2, v + 2 + 2 * columns, v + 2 * columns)
            faces.extend([quad, tuple(i + 1 for i in reversed(quad))])
            for inside, (x, y) in zip(
                (row > 0, col < columns - 2, row < segments * 3 - 1, col > 0),
                zip(quad, quad[1:] + quad[:1]),
            ):
                if not inside:
                    faces.append((y, x, x + 1, y + 1))
    return verts, faces, groups


def reflect(vertices, faces, mirrored):
    if mirrored:
        return [(-v[0], v[1], v[2]) for v in vertices], [
            tuple(reversed(f)) for f in faces
        ]
    return vertices, faces


def build(context, design):
    validate(design)
    require(
        context.mode == "OBJECT" and context.scene.is_editable,
        "Switch to an editable scene in Object Mode",
    )
    layer = context.view_layer
    selected, active = list(context.selected_objects), layer.objects.active
    owner = uuid4().hex
    collection = bpy.data.collections.new("Agama Organic")
    context.scene.collection.children.link(collection)
    collection["agama_organic"] = owner
    created, meshes = [], []
    armature = None
    lookup = {p["id"]: p for p in design["parts"]}

    def object_for(name, data):
        obj = bpy.data.objects.new(name, data)
        created.append(obj)
        collection.objects.link(obj)
        obj["agama_organic"] = owner
        return obj

    def surface(key, kind, vertices, faces, binding, mirrored):
        vertices, faces = reflect(vertices, faces, mirrored)
        mesh = bpy.data.meshes.new(key + " " + kind)
        meshes.append(mesh)
        mesh.from_pydata(vertices, [], faces)
        mesh.update()
        require(
            not mesh.validate() and all(f.area > 1e-10 for f in mesh.polygons),
            "Degenerate organic mesh",
        )
        obj = object_for(key + " " + kind, mesh)
        obj["organic_part"], obj["organic_kind"] = key, kind
        mesh.polygons.foreach_set("use_smooth", [True] * len(mesh.polygons))
        if binding is None:
            obj.hide_render = obj.hide_viewport = True
            obj.parent = rig
            return
        groups = {}
        for i, entry in enumerate(binding):
            for name, value in entry.items():
                if name not in groups:
                    groups[name] = obj.vertex_groups.new(name=name)
                groups[name].add([i], value, "REPLACE")
        obj.parent = rig
        deform = obj.modifiers.new("Organic deformation", "ARMATURE")
        deform.object = rig
        deform.use_deform_preserve_volume = True
        return obj

    try:
        armature = bpy.data.armatures.new("Agama skeleton")
        rig = object_for("Agama organic rig", armature)
        rig.show_in_front = True
        armature.display_type = "STICK"
        for obj in selected:
            obj.select_set(False)
        rig.select_set(True)
        layer.objects.active = rig
        bpy.ops.object.mode_set(mode="EDIT")
        for part in design["parts"]:
            for key, mirrored in variants(part):
                parent = None
                if part["parent"]:
                    p, seg = part["parent"]
                    suffix = "_m" if mirrored and lookup[p]["mirror"] else ""
                    parent = armature.edit_bones[f"{p}{suffix}.{seg}"]
                nodes, _ = reflect(part["nodes"], (), mirrored)
                labels = LANDMARKS[part["role"]]
                for i, (head, tail) in enumerate(zip(nodes, nodes[1:])):
                    bone = armature.edit_bones.new(f"{key}.{i}")
                    bone.head, bone.tail = head[:3], tail[:3]
                    bone.parent = parent
                    bone.use_connect = (
                        parent is not None and (bone.head - parent.tail).length < 1e-5
                    )
                    if labels:
                        bone["from_landmark"], bone["to_landmark"] = labels[i : i + 2]
                    parent = bone
        bpy.ops.object.mode_set(mode="OBJECT")
        for part in design["parts"]:
            nodes = part["nodes"]
            dense, dense_faces, _, _ = loft(
                nodes,
                part["profile"],
                [*MUSCLE_FIELDS.get(part["role"], {}).values(), *part["strokes"]],
                24,
                6,
            )
            cage, faces, stations = retopology(
                dense, dense_faces, nodes, part["profile"]
            )
            for key, mirrored in variants(part):
                surface(key, "sculpt", dense, dense_faces, None, mirrored)
                binding = [weights(key, s, len(nodes) - 1) for s in stations]
                obj = surface(key, "cage", cage, faces, binding, mirrored)
                obj["organic_guide"] = json.dumps(
                    {"nodes": nodes, "profile": part["profile"], "mirror": mirrored}
                )
        for web in design["webs"]:
            a, b = lookup[web["a"]], lookup[web["b"]]
            for key, mirrored in variants(web):
                suffix = "_m" if mirrored else ""
                vs, fs, groups = membrane(a, b, a["id"] + suffix, b["id"] + suffix)
                surface(key, "web", vs, fs, groups, mirrored)
        layer.update()
        return collection, rig
    except Exception:
        if context.mode == "EDIT_ARMATURE":
            bpy.ops.object.mode_set(mode="OBJECT")
        for obj in reversed(created):
            bpy.data.objects.remove(obj, do_unlink=True)
        for mesh in meshes:
            bpy.data.meshes.remove(mesh)
        if armature is not None:
            bpy.data.armatures.remove(armature)
        bpy.data.collections.remove(collection)
        raise
    finally:
        for obj in list(context.selected_objects):
            obj.select_set(False)
        for obj in selected:
            obj.select_set(True)
        layer.objects.active = active


def project_sculpt(cage):
    """Apply projection as an editable shape key on the original rest topology."""
    require(
        cage is not None
        and cage.get("organic_kind") == "cage"
        and cage.is_editable
        and cage.data.is_editable
        and cage.data.users == 1,
        "Select an editable organic cage",
    )
    owner = cage.get("agama_organic")
    require(
        bool(owner) and len(cage.users_collection) == 1, "Ambiguous organic cage owner"
    )
    collection = cage.users_collection[0]
    require(collection.get("agama_organic") == owner, "Unknown organic collection")
    matches = [
        o
        for o in collection.objects
        if o.get("agama_organic") == owner
        and o.get("organic_part") == cage.get("organic_part")
        and o.get("organic_kind") == "sculpt"
    ]
    require(
        len(matches) == 1 and matches[0].type == "MESH",
        "Expected one matching rest sculpt",
    )
    source = matches[0]
    require(
        source.matrix_world == cage.matrix_world,
        "Align sculpt and cage object transforms first",
    )
    require(
        len(source.data.vertices) <= 20000 and len(source.data.loops) <= 100000,
        "Sculpt exceeds projection budget",
    )
    raw = cage.get("organic_guide")
    require(
        isinstance(raw, str) and len(raw) <= 4096, "Missing or oversized cage guide"
    )
    guide = decode_json(raw.encode())
    fields(guide, ("nodes", "mirror", "profile"))
    ac.organic_nodes(guide["nodes"])
    require(
        type(guide["mirror"]) is bool and guide["profile"] in ("round", "keel", "lens"),
        "Invalid cage profile",
    )
    verts, faces = reflect(
        [v.co for v in source.data.vertices],
        [p.vertices[:] for p in source.data.polygons],
        guide["mirror"],
    )
    cage_verts, cage_faces, _ = retopology(
        verts, faces, guide["nodes"], guide["profile"]
    )
    cage_verts, cage_faces = reflect(cage_verts, cage_faces, guide["mirror"])
    require(
        len(cage.data.vertices) == len(cage_verts)
        and len(cage.data.polygons) == len(cage_faces)
        and all(
            tuple(f.vertices) == tuple(g)
            for f, g in zip(cage.data.polygons, cage_faces)
        ),
        "Cage topology has changed",
    )
    keys = cage.data.shape_keys
    require(
        not keys
        or (
            keys.use_relative
            and len(keys.key_blocks) < 16
            and all(k.value == 0 for k in list(keys.key_blocks)[1:])
        ),
        "Disable existing shapes before projecting another sculpt",
    )
    if not keys:
        cage.shape_key_add(name="Basis", from_mix=False)
    key = cage.shape_key_add(name="Projected sculpt", from_mix=False)
    for point, co in zip(key.data, cage_verts):
        point.co = co
    key.value = 1
    return key


def inspect_pose(context, active):
    """Compare the currently evaluated skin with the editable base in object space."""
    require(
        active is not None and len(active.users_collection) == 1,
        "Select an organic model",
    )
    collection = active.users_collection[0]
    owner = active.get("agama_organic")
    require(
        owner and collection.get("agama_organic") == owner,
        "Select an owned organic model",
    )
    skins = [
        o
        for o in collection.objects
        if o.get("agama_organic") == owner and o.get("organic_kind") in ("cage", "web")
    ]
    require(0 < len(skins) <= 48, "Unexpected skin count")
    result = {
        "parts": len(skins),
        "min_edge_ratio": 1.0,
        "max_edge_ratio": 1.0,
        "flagged": [],
    }
    depsgraph = context.evaluated_depsgraph_get()
    for obj in skins:
        require(
            obj.type == "MESH"
            and len(obj.data.edges) <= 8192
            and len(obj.modifiers) == 1
            and obj.modifiers[0].type == "ARMATURE",
            "Expected a bounded armature skin",
        )
        evaluated = obj.evaluated_get(depsgraph).data
        require(
            len(evaluated.vertices) == len(obj.data.vertices),
            "Unexpected evaluated topology",
        )
        low, high = 1.0, 1.0
        for edge in obj.data.edges:
            a, b = edge.vertices
            rest = (obj.data.vertices[a].co - obj.data.vertices[b].co).length
            posed = (evaluated.vertices[a].co - evaluated.vertices[b].co).length
            require(
                rest > 1e-8 and math.isfinite(posed), "Invalid edge for pose comparison"
            )
            low, high = min(low, posed / rest), max(high, posed / rest)
        if low < 0.45 or high > 1.75 or any(f.area <= 1e-9 for f in evaluated.polygons):
            result["flagged"].append(obj["organic_part"])
        result["min_edge_ratio"] = min(low, result["min_edge_ratio"])
        result["max_edge_ratio"] = max(high, result["max_edge_ratio"])
    return result
