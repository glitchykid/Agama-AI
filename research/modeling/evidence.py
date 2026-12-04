"""Run inside disposable Blender. Preserve original editable asset data and evaluate the actual surface."""

import bpy
from mathutils import Vector
from bl_ext.user_default.agama_ai.game_checks import atlas_metrics
from bl_ext.user_default.agama_ai.inspector import (
    counts,
    geometry_health,
    measured_bounds,
)


def material_info(mat):
    out = {"name": mat.name, "principled": False, "texture_inputs": {}}
    if not mat.use_nodes:
        return out

    def ancestors(socket):
        pending = [link.from_node for link in socket.links]
        seen = set()
        while pending:
            node = pending.pop()
            if node in seen:
                continue
            seen.add(node)
            pending.extend(link.from_node for s in node.inputs for link in s.links)
        return seen

    for output in mat.node_tree.nodes:
        if output.type != "OUTPUT_MATERIAL" or not output.is_active_output:
            continue
        for node in ancestors(output.inputs["Surface"]):
            if node.type != "BSDF_PRINCIPLED":
                continue
            out["principled"] = True
            for channel in ("Base Color", "Metallic", "Roughness", "Normal"):
                images = [
                    n.image
                    for n in ancestors(node.inputs[channel])
                    if n.type == "TEX_IMAGE" and n.image
                ]
                if images:
                    out["texture_inputs"][channel] = [
                        {"name": im.name, "size": list(im.size)} for im in images
                    ]
    return out


def inspect(ctx, objects, case):
    rows = []
    for obj in objects:
        evaluated = obj.evaluated_get(ctx.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        try:
            bounds = measured_bounds(mesh, obj.matrix_world)
            row = dict(
                id=obj.get("agama_id"),
                type=obj.type,
                editable=bool(obj.is_editable and obj.data.is_editable),
                base_vertices=len(obj.data.vertices) if obj.type == "MESH" else None,
                counts=counts(mesh),
                bounds=bounds,
                health=geometry_health(mesh),
                quads=sum(len(f.vertices) == 4 for f in mesh.polygons),
                ngons=sum(len(f.vertices) > 4 for f in mesh.polygons),
                materials=[
                    material_info(s.material) for s in obj.material_slots if s.material
                ],
                modifiers=[m.type for m in obj.modifiers],
                uv_layers=len(mesh.uv_layers),
                uv=None,
            )
            if mesh.uv_layers.active and mesh.loop_triangles:
                uv = mesh.uv_layers.active.data
                triangles, areas = [], []
                for tri in mesh.loop_triangles:
                    triangles.append([tuple(uv[i].uv) for i in tri.loops])
                    a, b, c = [
                        obj.matrix_world @ mesh.vertices[i].co for i in tri.vertices
                    ]
                    areas.append((b - a).cross(c - a).length / 2)
                try:
                    row["uv"] = atlas_metrics(triangles, areas, 1024, 0)
                except ValueError as exc:
                    row["uv"] = {"unresolved": str(exc)}
            rows.append(row)
        finally:
            evaluated.to_mesh_clear()
    bounds = [r["bounds"] for r in rows if r["bounds"]]
    lo = [min(b["min"][i] for b in bounds) for i in range(3)] if bounds else [0] * 3
    hi = [max(b["max"][i] for b in bounds) for i in range(3)] if bounds else [0] * 3
    dims = [b - a for a, b in zip(lo, hi)]
    value = dims["xyz".index(case["axis"])]
    return dict(
        objects=rows,
        dimensions=dims,
        bounds=[lo, hi],
        triangles=sum(r["counts"]["triangles"] for r in rows),
        extent_check=dict(
            expected=case["extent"],
            measured=value,
            axis=case["axis"],
            tolerance=case["tolerance"],
            passed=bool(rows and abs(value / case["extent"] - 1) <= case["tolerance"]),
        ),
        game_ready="unverified: no export and engine round-trip in this experiment",
        render_ready="independent presentation and material review required",
    )


def studio(folder, collection, metrics):
    scene = bpy.data.scenes.new("Agama benchmark evidence")
    if collection:
        scene.collection.children.link(collection)
    camera = bpy.data.cameras.new("Audit camera")
    obj = bpy.data.objects.new("Audit camera", camera)
    scene.collection.objects.link(obj)
    scene.camera = obj
    low, high = map(Vector, metrics["bounds"])
    center = (high + low) * 0.5
    span = max(0.01, (high - low).length)
    camera.type = "ORTHO"
    camera.ortho_scale = span * 1.12
    camera.clip_start = span * 0.001
    camera.clip_end = span * 10

    def angle(direction):
        offset = Vector(direction).normalized() * span * 2.5
        obj.location = center + offset
        obj.rotation_euler = (-offset).to_track_quat("-Z", "Y").to_euler()

    angle((1.3, -2, 0.85))
    scene.world = bpy.data.worlds.new("Audit gray world")
    scene.world.use_nodes = True
    scene.world.node_tree.nodes.get("Background").inputs[0].default_value = (
        0.18,
        0.18,
        0.18,
        1,
    )
    for label, offset, power in (
        ("Key", (1, -2, 3), 100),
        ("Fill", (-2, -1, 1), 55),
        ("Rim", (1, 2, 2), 85),
    ):
        light = bpy.data.lights.new(label, "AREA")
        light.energy = power * span**2
        light.shape = "DISK"
        light.size = 1.8 * span
        lamp = bpy.data.objects.new(label, light)
        scene.collection.objects.link(lamp)
        lamp.location = center + Vector(offset) * span
        lamp.rotation_euler = (
            (center - lamp.location).to_track_quat("-Z", "Y").to_euler()
        )
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 8
    scene.render.threads_mode = "FIXED"
    scene.render.threads = 2
    scene.render.resolution_x = scene.render.resolution_y = 512
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    bpy.data.libraries.write(str(folder / "asset.blend"), {scene}, compress=True)

    def render(filename):
        scene.render.filepath = str(folder / filename)
        bpy.ops.render.render(scene=scene.name, write_still=True)

    render("final.png")
    clay = bpy.data.materials.new("Diagnostic clay")
    clay.diffuse_color = (0.55, 0.55, 0.55, 1)
    scene.view_layers[0].material_override = clay
    render("clay.png")
    wire = bpy.data.materials.new("Diagnostic triangulated wire")
    wire.use_nodes = True
    nodes = wire.node_tree.nodes
    edge = nodes.new("ShaderNodeWireframe")
    edge.use_pixel_size = True
    edge.inputs[0].default_value = 1.15
    mix = nodes.new("ShaderNodeMixRGB")
    mix.inputs[1].default_value = (0.64, 0.64, 0.64, 1)
    mix.inputs[2].default_value = (0.015, 0.015, 0.015, 1)
    wire.node_tree.links.new(edge.outputs[0], mix.inputs[0])
    wire.node_tree.links.new(
        mix.outputs[0], nodes.get("Principled BSDF").inputs["Base Color"]
    )
    scene.view_layers[0].material_override = wire
    render("wire.png")
    scene.view_layers[0].material_override = None
    for name, direction in (
        ("front", (0, -1, 0)),
        ("side", (1, 0, 0)),
        ("top", (0, 0, 1)),
    ):
        angle(direction)
        render(name + ".png")
