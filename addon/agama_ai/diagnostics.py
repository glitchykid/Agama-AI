"""Orthographic diagnostic cameras rasterize evaluated asset triangles into private RGB buffers."""

import base64
from pathlib import Path
import struct
import time

import bpy
import numpy as np

from .agent_engine import owned, root_for
from .contract import require
from .raster import BACKGROUND, SIDE, rgb_frame, project, unpack
from .quality import front_silhouette, iou


def reference_guard(reference):
    template = front_silhouette(base64.b64decode(reference))
    require(bool(template), "Select an aligned front reference with a clear foreground")

    def measure(context, asset):
        triangles, colors = unpack(snapshot(context, asset))
        front, _ = project(triangles, colors, (0, -1, 0), False, time.monotonic() + 1)
        mask = front_silhouette(base64.b64decode(front))
        require(bool(mask), "Cannot verify the candidate front silhouette")
        return {"front_iou": iou(template, mask)}

    return measure


def reference_frame(filename):
    path = Path(bpy.path.abspath(filename))
    require(path.is_file() and path.stat().st_size <= 8 * 1024**2, "Select a local PNG up to 8 MiB")
    with path.open("rb") as source:
        header = source.read(24)
    require(
        len(header) == 24 and header[:8] == bytes.fromhex("89504e470d0a1a0a") and header[12:16] == b"IHDR",
        "Reference must be a PNG",
    )
    width, height = struct.unpack(">II", header[16:])
    require(
        0 < width <= 4096 and 0 < height <= 4096 and width * height <= 4194304,
        "Reference exceeds 4 megapixels",
    )
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        require(tuple(image.size) == (width, height), "Invalid reference dimensions")
        factor = SIDE / max(width, height)
        w, h = max(1, round(width * factor)), max(1, round(height * factor))
        image.scale(w, h)
        rgba = np.empty(w * h * 4, dtype=np.float32)
        image.pixels.foreach_get(rgba)
        rgba = rgba.reshape(h, w, 4)[::-1]
        linear = np.clip(rgba[:, :, :3], 0, 1)
        rgb = 255 * np.where(linear <= 0.0031308, linear * 12.92, 1.055 * linear ** (1 / 2.4) - 0.055)
        alpha = rgba[:, :, 3:4]
        composite = alpha * rgb + (1 - alpha) * BACKGROUND
        canvas = np.empty((SIDE, SIDE, 3), np.uint8)
        canvas[:] = composite[0, 0]
        x, y = (SIDE - w) // 2, (SIDE - h) // 2
        canvas[y : y + h, x : x + w] = composite
        return rgb_frame(canvas)
    finally:
        bpy.data.images.remove(image)


def surface(material):
    if material is None:
        return (0.55, 0.55, 0.55, 0.0, 0.5)
    color, metallic, roughness = material.diffuse_color, material.metallic, material.roughness
    if material.use_nodes and material.node_tree:
        output = next(
            (n for n in material.node_tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output), None
        )
        if output and output.inputs["Surface"].is_linked:
            shader = output.inputs["Surface"].links[0].from_node
            if shader.type == "BSDF_PRINCIPLED":
                base = shader.inputs["Base Color"]
                color = color if base.is_linked else base.default_value
                metallic = shader.inputs["Metallic"].default_value
                roughness = shader.inputs["Roughness"].default_value
    return (*color[:3], metallic, roughness)


def snapshot(context, asset):
    graph = context.evaluated_depsgraph_get()
    triangles, colors = [], []
    for obj in owned(context.scene, root_for(context.scene, asset)).values():
        evaluated = obj.evaluated_get(graph)
        mesh = evaluated.to_mesh()
        try:
            mesh.calc_loop_triangles()
            require(len(triangles) + len(mesh.loop_triangles) <= 4000, "Diagnostic limit is 4000 triangles")
            positions = [tuple(evaluated.matrix_world @ v.co) for v in mesh.vertices]
            palette = [surface(m) for m in mesh.materials]
            for tri in mesh.loop_triangles:
                triangles.append([positions[i] for i in tri.vertices])
                colors.append(
                    palette[tri.material_index] if tri.material_index < len(palette) else surface(None)
                )
        finally:
            evaluated.to_mesh_clear()
    require(bool(triangles), "No diagnostic geometry")
    packet = np.column_stack((np.reshape(triangles, (-1, 9)), colors)).astype("<f4")
    return base64.b64encode(packet.tobytes()).decode("ascii")
