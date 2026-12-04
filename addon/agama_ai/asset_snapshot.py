"""Read and restore bounded, scene-independent static Agama asset geometry."""

import json
import math

import bpy
from mathutils import Vector

from .agent_engine import inspect_asset, owned, root_for
from .contract import require
from .diagnostics import surface
from .game_mesh import obj_from
from .inspector import geometry_health


def snapshot(context, asset):
    inspect_asset(context, asset)
    scene = context.scene
    parts = owned(scene, root_for(scene, asset))
    require(parts, "Select a part of an Agama asset")
    unit = scene.unit_settings.scale_length if scene.unit_settings.system != "NONE" else 1
    result = []
    graph = context.evaluated_depsgraph_get()
    for key, obj in sorted(parts.items()):
        ev = obj.evaluated_get(graph)
        mesh = ev.to_mesh()
        try:
            world = ev.matrix_world
            det = world.to_3x3().determinant()
            require(abs(det) > 1e-12, "Cannot prepare a singular transform")
            normal_matrix = world.to_3x3().inverted().transposed()
            coords = [tuple((world @ v.co) * unit) for v in mesh.vertices]
            require(
                all(math.isfinite(c) and abs(c) <= 10000 for p in coords for c in p),
                "Invalid world coordinates",
            )
            pbr = []
            for m in list(mesh.materials) or [None]:
                if m and m.use_nodes:
                    out = next(
                        (n for n in m.node_tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output),
                        None,
                    )
                    link = out.inputs["Surface"].links if out else []
                    shader = link[0].from_node if link else None
                    require(
                        shader
                        and shader.type == "BSDF_PRINCIPLED"
                        and not any(s.is_linked for s in shader.inputs),
                        "Asset preparation requires constant Principled source materials.",
                    )
                    require(
                        shader.inputs["Alpha"].default_value == 1
                        and shader.inputs["Transmission Weight"].default_value == 0
                        and shader.inputs["Coat Weight"].default_value == 0
                        and (
                            shader.inputs["Emission Strength"].default_value == 0
                            or not any(shader.inputs["Emission Color"].default_value[:3])
                        ),
                        "Use opaque, non-emissive base materials",
                    )
                values = surface(m)
                require(all(math.isfinite(c) and 0 <= c <= 1 for c in values), "Invalid source material")
                pbr.append(values)
            vertices, normals, slots = [], [], []
            for face in mesh.polygons:
                corners = list(face.loop_indices)
                if det < 0:
                    corners.reverse()
                vertices.append([mesh.loops[i].vertex_index for i in corners])
                normals.extend(
                    tuple((normal_matrix @ mesh.corner_normals[i].vector).normalized()) for i in corners
                )
                slots.append(face.material_index)
            result.append(
                {
                    "id": key,
                    "metres_per_unit": unit,
                    "source_matrix_world": [list(row) for row in world],
                    "vertices": coords,
                    "faces": vertices,
                    "normals": normals,
                    "materials": pbr,
                    "slots": slots,
                }
            )
            if mesh.uv_layers.active:
                uv = mesh.uv_layers.active.data
                result[-1]["source_uv"] = [
                    tuple(uv[i].uv)
                    for p in mesh.polygons
                    for i in (reversed(p.loop_indices) if det < 0 else p.loop_indices)
                ]
                tag = mesh.attributes.get("agama_uv_stack")
                if tag and tag.domain == "FACE" and tag.data_type == "INT":
                    result[-1]["stacks"] = [x.value for x in tag.data]
        finally:
            ev.to_mesh_clear()
    return json.dumps(result, allow_nan=False, separators=(",", ":")).encode()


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
            raise ValueError(f"{obj.name}: repair source topology before asset preparation")
        out.append(obj)
    return out
