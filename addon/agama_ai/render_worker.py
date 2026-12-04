"""Generate an editable presentation scene in a factory-startup Blender process."""

import hashlib
import json
import math
from pathlib import Path
import sys
import shutil

import bpy
from mathutils import Vector
import numpy as np

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    __package__ = Path(__file__).resolve().parent.name

from .game_mesh import bounds, obj_from
from .asset_snapshot import source_parts
from .offline_worker import stage as progress
from .render_config import improved, validate, radiance_size

# Elevation, lens, key/fill/rim powers, floor reflectance and camera direction.
LOOKS = {
    "STUDIO": (0.62, 55, (65, 38, 95), (0.18, 0.20, 0.24), 0.70),
    "PRODUCT": (0.42, 72, (90, 52, 100), (0.56, 0.56, 0.56), 0.52),
    "CINEMATIC": (0.25, 46, (72, 15, 130), (0.034, 0.045, 0.065), 0.86),
}


def collection(scene, name):
    group = bpy.data.collections.new(name)
    scene.collection.children.link(group)
    return group


def move(obj, group):
    for previous in list(obj.users_collection):
        previous.objects.unlink(obj)
    group.objects.link(obj)


def finish_material(mat, micro, scale, finish):
    tree = mat.node_tree
    nodes, links = tree.nodes, tree.links
    shader = nodes.get("Principled BSDF")
    shader.location = (280, 100)
    nodes.get("Material Output").location = (620, 100)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.label = "Surface grain"
    noise.location = (-620, 120)
    noise.inputs["Scale"].default_value = 130
    noise.inputs["Detail"].default_value = 3
    rough = nodes.new("ShaderNodeValToRGB")
    rough.label = "Finish roughness range"
    rough.location = (-180, 180)
    if finish != "SOURCE":
        palettes = {
            "WALNUT": ((0.052, 0.015, 0.006), (0.37, 0.14, 0.040), 0.0, 0.42, 0.16),
            "BRASS": ((0.39, 0.17, 0.052), (0.71, 0.42, 0.15), 0.88, 0.29, 0.10),
            "GLAZE": ((0.012, 0.105, 0.122), (0.045, 0.32, 0.30), 0.0, 0.25, 0.56),
        }
        dark, light, metal, roughness, coat = palettes[finish]
        tex = nodes.new("ShaderNodeTexCoord")
        tex.location = (-1150, 400)
        texture = nodes.new(
            "ShaderNodeTexWave" if finish == "WALNUT" else "ShaderNodeTexNoise"
        )
        texture.location = (-870, 440)
        texture.inputs["Scale"].default_value = 3.7 if finish == "WALNUT" else 7.0
        if finish == "WALNUT":
            texture.inputs["Distortion"].default_value = 7
            texture.bands_direction = "Z"
        palette = nodes.new("ShaderNodeValToRGB")
        palette.location = (-400, 460)
        palette.label = finish.title() + " tones"
        for stop, rgb in zip(palette.color_ramp.elements, (dark, light)):
            stop.color = (*rgb, 1)
        links.new(tex.outputs["Generated"], texture.inputs["Vector"])
        links.new(texture.outputs["Fac"], palette.inputs["Fac"])
        links.new(palette.outputs["Color"], shader.inputs["Base Color"])
        shader.inputs["Metallic"].default_value = metal
        shader.inputs["Roughness"].default_value = roughness
    else:
        coat = 0.12
    base = shader.inputs["Roughness"].default_value
    for stop, delta in zip(rough.color_ramp.elements, (-0.22, 0.22)):
        value = min(1, max(0.04, base + micro * delta))
        stop.color = (value, value, value, 1)
    bump = nodes.new("ShaderNodeBump")
    bump.location = (-100, -100)
    bump.inputs["Distance"].default_value = scale * 0.0007
    bump.inputs["Strength"].default_value = micro * 0.5
    shader.inputs["Coat Weight"].default_value = coat
    links.new(noise.outputs["Fac"], rough.inputs["Fac"])
    links.new(noise.outputs["Fac"], bump.inputs["Height"])
    links.new(rough.outputs["Color"], shader.inputs["Roughness"])
    links.new(bump.outputs["Normal"], shader.inputs["Normal"])
    return rough


def rig(scene, packet, cfg, folder, credit):
    low, high = map(Vector, bounds([v for part in packet for v in part["vertices"]]))
    center = (low + high) / 2
    scale = (high - low).length
    if not 0.001 <= scale <= 1000:
        raise ValueError(
            "Presentation requires a subject diagonal between 1 mm and 1 km"
        )
    models = collection(scene, "Subject")
    finishes = []
    for part, obj in zip(packet, source_parts(packet, center)):
        obj.name = part["id"]
        move(obj, models)
        if cfg["detail"]:
            mod = obj.modifiers.new("Highlight bevel", "BEVEL")
            mod.width = min(d for d in obj.dimensions if d > 0) * 0.027
            mod.segments = cfg["detail"]
            mod.limit_method = "ANGLE"
            mod.harden_normals = True
        finishes.extend(
            finish_material(m, cfg["micro"], scale, cfg["finish"])
            for m in obj.data.materials
        )
    graph = bpy.context.evaluated_depsgraph_get()
    levels = cfg["subdivision"]
    tris = 0
    for obj in models.objects:
        mesh = obj.evaluated_get(graph).data
        # Each polygon corner becomes one quad on the first Catmull-Clark level.
        tris += (
            len(mesh.loops) * 2 * 4 ** (levels - 1)
            if levels
            else sum(len(face.vertices) - 2 for face in mesh.polygons)
        )
    if not 0 < tris <= 350_000:
        raise ValueError("Reduce surface subdivision to fit the 350,000 triangle limit")
    if levels:
        for obj in models.objects:
            mod = obj.modifiers.new("Surface subdivision", "SUBSURF")
            mod.levels = mod.render_levels = levels
    # Place the floor against the actual finished mesh, including subdivision shrinkage.
    graph = bpy.context.evaluated_depsgraph_get()
    bottom = min(
        v.co.z for obj in models.objects for v in obj.evaluated_get(graph).data.vertices
    )
    style = cfg["style"]
    elevation, lens, powers, floor_color, angle = LOOKS[style]
    stage = collection(scene, "Stage")
    floor = obj_from(
        "Seamless floor",
        [
            (x * scale * 200, y * scale * 200, bottom - scale * 0.0003)
            for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1))
        ],
        [(0, 1, 2, 3)],
    )
    move(floor, stage)
    floor_mat = bpy.data.materials.new("Backdrop")
    floor_mat.use_nodes = True
    floor_mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (
        *floor_color,
        1,
    )
    floor.data.materials.append(floor_mat)
    world = bpy.data.worlds.new("Studio environment")
    scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    background.inputs["Color"].default_value = (0.38, 0.42, 0.5, 1)
    background.inputs["Strength"].default_value = 0.35
    environment = None
    if credit:
        file = folder / "environment.hdr"
        data = file.read_bytes()
        size = radiance_size(data)
        img = bpy.data.images.load(str(file))
        if tuple(img.size) != size:
            raise ValueError("HDRI image could not be decoded")
        img.pack()
        img.filepath = "//environment.hdr"
        tex = world.node_tree.nodes.new("ShaderNodeTexEnvironment")
        tex.location = (-320, 0)
        tex.image = img
        world.node_tree.links.new(tex.outputs["Color"], background.inputs["Color"])
        world["Environment credit and license"] = credit
        environment = {
            "credit": credit,
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": size,
        }
    lights = collection(scene, "Lighting")
    lamps = []
    for name, direction, size, power in zip(
        ("Key", "Fill", "Rim"),
        ((-1.4, -1.9, 2.4), (1.7, -0.8, 1.1), (0.5, 1.9, 2.1)),
        (1.65, 1.4, 1.1),
        powers,
    ):
        data = bpy.data.lights.new(name, "AREA")
        data.energy = power * scale**2 * cfg["power"]
        data.shape = "DISK"
        data.size = size * scale
        if style == "CINEMATIC":
            data.color = (0.50, 0.72, 1) if name == "Rim" else (1, 0.80, 0.60)
        obj = bpy.data.objects.new(name, data)
        lights.objects.link(obj)
        obj.location = Vector(direction) * scale
        obj.rotation_euler = (-obj.location).to_track_quat("-Z", "Y").to_euler()
        lamps.append(data)
    cameras = collection(scene, "Camera rig")
    orbit = bpy.data.objects.new("Camera orbit", None)
    cameras.objects.link(orbit)
    data = bpy.data.cameras.new("Presentation lens")
    cam = bpy.data.objects.new("Presentation camera", data)
    cameras.objects.link(cam)
    scene.camera = cam
    cam.parent = orbit
    data.lens = lens
    aspect = min(cfg["width"], cfg["height"]) / max(cfg["width"], cfg["height"])
    # Fit a bounding sphere at every azimuth, including portrait output.
    distance = 0.54 * scale / math.sin(math.atan(18 * aspect / lens))
    cam.location = Vector((angle, -1, elevation)).normalized() * distance
    cam.rotation_euler = (-cam.location).to_track_quat("-Z", "Y").to_euler()
    data.clip_start, data.clip_end = scale * 0.001, distance + scale * 300
    data.dof.use_dof = bool(cfg["fstop"])
    if cfg["fstop"]:
        data.dof.aperture_fstop = cfg["fstop"]
        data.dof.focus_object = orbit
    scene.frame_end = cfg["frames"]
    if scene.frame_end > 1:
        for frame in range(1, scene.frame_end + 2):
            orbit.rotation_euler.z = math.tau * (frame - 1) / scene.frame_end
            orbit.keyframe_insert(data_path="rotation_euler", index=2, frame=frame)
        scene.frame_set(1)
    return floor, cam, lamps, finishes, environment, tris


def render(scene, path):
    if bpy.ops.render.render() != {"FINISHED"}:
        raise ValueError("Blender could not render the scene")
    # save_render accepts a literal file path, including braces in a user's directory.
    bpy.data.images["Render Result"].save_render(str(path), scene=scene)
    if not path.is_file():
        raise ValueError("Blender could not write the render")


def assess(path, subject=True):
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        w, h = image.size
        pixels = np.empty(w * h * 4, dtype=np.float32)
        image.pixels.foreach_get(pixels)
        rgba = pixels.reshape(h, w, 4)
        mask = rgba[:, :, 3] > 0.7
        y, x = np.nonzero(mask)
        if len(x) < 8:
            raise ValueError("The camera cannot see the subject")
        luma = rgba[:, :, :3][mask] @ np.array(
            [0.2126, 0.7152, 0.0722], dtype=np.float32
        )
        p05, median, p95 = map(float, np.percentile(luma, (5, 50, 95)))
        metrics = {
            "median": median,
            "contrast": p95 - p05,
            "clipped": float(np.mean(luma > 0.96)),
        }
        if subject:
            dx, dy = (
                (x.max() + x.min() + 1) / (2 * w) - 0.5,
                (y.max() + y.min() + 1) / (2 * h) - 0.5,
            )
            metrics.update(
                extent=float(
                    max((x.max() - x.min() + 1) / w, (y.max() - y.min() + 1) / h)
                ),
                offset=float(abs(dx) + abs(dy)),
                center=[float(dx), float(dy)],
                touches_border=bool(
                    min(x.min(), y.min(), w - 1 - x.max(), h - 1 - y.max()) == 0
                ),
            )
        return metrics
    finally:
        bpy.data.images.remove(image)


def set_quality(scene, cfg, preview):
    factor = min(1, 192 / max(cfg["width"], cfg["height"])) if preview else 1
    scene.render.resolution_x = max(4, round(cfg["width"] * factor))
    scene.render.resolution_y = max(4, round(cfg["height"] * factor))
    samples = min(cfg["samples"], 8) if preview else cfg["samples"]
    scene.cycles.samples = scene.eevee.taa_render_samples = samples


def review(scene, cfg, folder, floor, cam, lights, finishes):
    set_quality(scene, cfg, True)
    scene.render.film_transparent = floor.hide_render = True

    def preview():
        path = folder / "preview.png"
        render(scene, path)
        return assess(path)

    before = preview()
    original = cam.location.copy(), cam.data.shift_x, cam.data.shift_y
    energies = [light.energy for light in lights]
    stops = [r.color_ramp.elements[0].color[:] for r in finishes]
    scale = min(1.35, max(0.56, before["extent"] / 0.77))
    # The sphere fit protects the rest of the orbit for turntables.
    if cfg["frames"] == 1:
        cam.location *= scale
        dx, dy = before["center"]
        side = max(cfg["width"], cfg["height"])
        cam.data.shift_x += dx * cfg["width"] / side
        cam.data.shift_y += dy * cfg["height"] / side
    gain = min(2.4, max(0.45, 0.30 / max(0.01, before["median"])))
    for light in lights:
        light.energy *= gain
    if before["contrast"] < 0.14:
        lights[1].energy *= 0.65
        for ramp, color in zip(finishes, stops):
            rough = max(0.04, color[0] * 0.65)
            ramp.color_ramp.elements[0].color = (rough, rough, rough, 1)
    changes = {
        "camera_distance_ratio": cam.location.length / original[0].length,
        "light_power_ratios": [light.energy / power for light, power in zip(lights, energies)],
        "roughness_adjusted": before["contrast"] < 0.14,
    }
    after = preview()
    accepted = improved(before, after)
    if not accepted:
        cam.location, cam.data.shift_x, cam.data.shift_y = original
        for light, power in zip(lights, energies):
            light.energy = power
        for ramp, color in zip(finishes, stops):
            ramp.color_ramp.elements[0].color = color
    scene.render.film_transparent = floor.hide_render = False
    set_quality(scene, cfg, False)
    return {
        "before": before,
        "candidate": after,
        "candidate_changes": changes,
        "accepted": accepted,
        "retained": after if accepted else before,
    }


def prepare(folder):
    request = json.loads((folder / "input.json").read_bytes())
    cfg = request["options"]
    validate(cfg)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = cfg["engine"]
    scene.cycles.device = "CPU"
    scene.cycles.max_bounces = 4
    scene.cycles.use_denoising = cfg["samples"] >= 4
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.fps = 24
    scene.view_settings.view_transform = "AgX"
    set_quality(scene, cfg, False)
    progress(folder, "Building presentation scene")
    floor, cam, lights, finishes, environment, tris = rig(
        scene, request["parts"], cfg, folder, request["credit"]
    )
    progress(folder, "Comparing rendered previews")
    review_data = review(scene, cfg, folder, floor, cam, lights, finishes)
    package = folder / "package"
    package.mkdir()
    frames = cfg["frames"]
    if frames > 1:
        (package / "frames").mkdir()
    for frame in range(1, frames + 1):
        progress(folder, f"Rendering frame {frame} of {frames}")
        scene.frame_set(frame)
        path = (
            package / "Presentation.png"
            if frames == 1
            else package / "frames" / f"{frame:04d}.png"
        )
        render(scene, path)
    hero = package / "Presentation.png"
    if frames > 1:
        shutil.copyfile(package / "frames" / "0001.png", hero)
    final = assess(hero, subject=False)
    if final["contrast"] < 0.001:
        raise ValueError("Presentation render has no measurable tonal range")
    scene.frame_set(1)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                area.spaces.active.region_3d.view_perspective = "CAMERA"
    scene.render.filepath = "//frames/" if frames > 1 else "//Presentation.png"
    if bpy.ops.wm.save_as_mainfile(
        filepath=str(package / "Presentation.blend"), relative_remap=False
    ) != {"FINISHED"}:
        raise ValueError("Could not save the editable presentation")
    return {
        "version": 1,
        "status": "completed",
        "options": cfg,
        "parts": len(request["parts"]),
        "triangles": tris,
        "environment": environment,
        "review": review_data,
        "final": final,
    }


if __name__ == "__main__":
    folder = Path(sys.argv[sys.argv.index("--") + 1])
    try:
        result = prepare(folder)
        (folder / "package" / "RenderReport.json").write_text(
            json.dumps(result, indent=2), encoding="utf-8"
        )
    except Exception as exc:
        result = {"version": 1, "status": "failed", "error": str(exc)[:400]}
        raise
    finally:
        (folder / "result.json").write_text(json.dumps(result), encoding="utf-8")
