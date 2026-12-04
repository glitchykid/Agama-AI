"""Offline Game Ready mode. Only numeric asset data reaches the isolated Blender worker."""

from dataclasses import dataclass
import hashlib
import json
import math
import os
from pathlib import Path
import subprocess
import tempfile
import time
from uuid import uuid4

import bpy
from bpy.app.translations import pgettext_iface as iface

from .agent_engine import inspect_asset, owned, root_for
from .contract import require
from .diagnostics import surface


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
                        "Game baking supports constant Principled materials. Textured or layered inputs require authoring.",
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


@dataclass
class Task:
    process: subprocess.Popen
    temp: tempfile.TemporaryDirectory
    dest: Path
    asset: str
    digest: bytes
    scene_id: int
    started: float


active = None


def stop():
    global active
    job, active = active, None
    if job:
        try:
            if job.process.poll() is None:
                job.process.kill()
                job.process.wait(timeout=5)
        finally:
            job.temp.cleanup()


def poll():
    job = active
    if not job:
        return None
    settings = bpy.context.window_manager.agama_game
    folder = Path(job.temp.name)
    waiting = False
    report = {}
    try:
        require(time.monotonic() - job.started < 300, "Game preparation exceeded five minutes")
        require(bpy.context.scene.session_uid == job.scene_id, "Active scene changed")
        if job.process.poll() is None:
            progress = folder / "progress"
            if progress.exists():
                settings.status = iface(progress.read_text(encoding="utf-8"))
            waiting = True
            return 0.2
        result = folder / "result.json"
        require(result.is_file(), "Game worker stopped before validation")
        result_data = json.loads(result.read_text(encoding="utf-8"))
        require(isinstance(result_data, dict) and "status" in result_data, "Invalid game validation report")
        report = result_data
        require(
            job.process.returncode == 0 and report["status"] == "passed",
            report.get("error", "Game validation failed"),
        )
        require(
            hashlib.sha256(snapshot(bpy.context, job.asset)).digest() == job.digest,
            "Asset changed during preparation",
        )
        require(not job.dest.exists(), "Destination already exists")
        (folder / "package").rename(job.dest)
        settings.result = str(job.dest)
        settings.report = json.dumps(report, indent=2)
        settings.status = iface("Validated · {count} exported files").format(count=len(report["roundtrip"]))
    except (OSError, RuntimeError, ValueError) as exc:
        settings.status = str(exc)[:384]
        report.update(status="failed", error=settings.status)
        settings.report = json.dumps(report, indent=2)
    finally:
        if not waiting:
            stop()
        for window in bpy.context.window_manager.windows:
            for area in window.screen.areas:
                if area.type == "VIEW_3D":
                    area.tag_redraw()
    return None


class AGAMA_PG_game(bpy.types.PropertyGroup):
    profile: bpy.props.EnumProperty(
        name="Engine",
        items=[
            ("UNITY", "Unity", "Metre scale, Y-up FBX"),
            ("UNREAL", "Unreal Engine", "Z-up FBX and UCX collision"),
        ],
    )
    budget: bpy.props.IntProperty(name="LOD0 triangle limit", default=2000, min=4, max=24000)
    resolution: bpy.props.EnumProperty(
        name="Atlas resolution",
        items=[(str(n), str(n), "Pixels per side") for n in (64, 128, 256, 512, 1024)],
        default="256",
    )
    density: bpy.props.FloatProperty(name="Minimum pixels / metre", default=8, min=0, max=10000)
    tolerance: bpy.props.FloatProperty(name="Max surface error (%)", default=8, min=0.01, max=25)
    pivot: bpy.props.EnumProperty(
        name="Pivot",
        items=[
            ("BASE", "Base center", "Bottom of world bounds"),
            ("CENTER", "Center", "Center of world bounds"),
            ("ORIGIN", "Scene origin", "Retain world origin"),
        ],
    )
    lods: bpy.props.IntProperty(name="Additional LODs", default=1, min=0, max=2)
    lod_ratio: bpy.props.FloatProperty(name="LOD triangle ratio", default=0.65, min=0.1, max=0.9)
    collision: bpy.props.BoolProperty(name="Convex collision per part", default=True)
    source_uv: bpy.props.BoolProperty(name="Require valid source UVs", default=False)
    formats: bpy.props.EnumProperty(
        name="Export formats",
        items=[
            ("FBX", "FBX", "FBX", 1),
            ("GLTF", "glTF", "JSON with external resources", 2),
            ("GLB", "GLB", "Binary glTF", 4),
        ],
        options={"ENUM_FLAG"},
        default={"GLB"},
    )
    directory: bpy.props.StringProperty(name="Output directory", subtype="DIR_PATH", options={"SKIP_SAVE"})
    status: bpy.props.StringProperty(options={"SKIP_SAVE"})
    result: bpy.props.StringProperty(options={"SKIP_SAVE"})
    report: bpy.props.StringProperty(options={"SKIP_SAVE"})


class AGAMA_OT_game(bpy.types.Operator):
    bl_idname = "agama.prepare_game"
    bl_label = "Prepare and export"
    bl_description = "Create a new verified package in the selected directory using the active Agama asset"

    @classmethod
    def poll(cls, ctx):
        from . import ui

        return (
            not active
            and not ui._pending
            and ctx.mode == "OBJECT"
            and ctx.active_object is not None
            and ctx.window_manager.agama_session.mode == "GAME"
        )

    def execute(self, ctx):
        global active
        s = ctx.window_manager.agama_game
        s.report = s.result = ""
        temp = None
        try:
            require(bool(s.directory) and bool(s.formats), "Choose an output directory and export formats")
            parent = Path(bpy.path.abspath(s.directory)).resolve()
            require(parent.is_dir(), "Select an existing output directory")
            asset = ctx.active_object.get("agama_job")
            require(
                isinstance(asset, str)
                and root_for(ctx.scene, asset)
                and ctx.active_object in root_for(ctx.scene, asset).all_objects[:],
                "Select a part of an Agama asset",
            )
            raw = snapshot(ctx, asset)
            options = {
                "profile": s.profile,
                "budget": s.budget,
                "side": int(s.resolution),
                "density": s.density,
                "pivot": s.pivot,
                "lods": s.lods,
                "lod_ratio": s.lod_ratio,
                "tolerance": s.tolerance / 100,
                "collision": s.collision,
                "source_uv": s.source_uv,
                "formats": sorted(s.formats),
            }
            temp = tempfile.TemporaryDirectory(dir=parent, prefix=".agama-work-")
            work = Path(temp.name)
            (work / "input.json").write_bytes(
                b'{"parts":' + raw + b',"options":' + json.dumps(options).encode() + b"}"
            )
            env = {
                k: v
                for k, v in os.environ.items()
                if k.upper()
                in {
                    "SYSTEMROOT",
                    "WINDIR",
                    "PATH",
                    "LANG",
                    "LC_ALL",
                    "TMP",
                    "TEMP",
                    "TMPDIR",
                    "HOME",
                    "USERPROFILE",
                    "APPDATA",
                    "LOCALAPPDATA",
                    "LD_LIBRARY_PATH",
                    "DYLD_LIBRARY_PATH",
                }
            }
            env["BLENDER_USER_RESOURCES"] = str(work / "profile")
            (work / "profile").mkdir()
            for suffix in ("CONFIG", "SCRIPTS", "EXTENSIONS", "DATAFILES"):
                path = work / "profile" / suffix.lower()
                path.mkdir()
                env["BLENDER_USER_" + suffix] = str(path)
            proc = subprocess.Popen(
                [
                    bpy.app.binary_path,
                    "--background",
                    "--factory-startup",
                    "--disable-autoexec",
                    "--offline-mode",
                    "--threads",
                    "2",
                    "--python-exit-code",
                    "1",
                    "--python",
                    str(Path(__file__).with_name("game_worker.py")),
                    "--",
                    str(work),
                ],
                cwd=work,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            active = Task(
                proc,
                temp,
                parent / ("Agama_" + uuid4().hex),
                asset,
                hashlib.sha256(raw).digest(),
                ctx.scene.session_uid,
                time.monotonic(),
            )
            s.status = iface("Preparing game asset")
            if not bpy.app.timers.is_registered(poll):
                bpy.app.timers.register(poll, first_interval=0.2)
        except (OSError, ValueError, RuntimeError) as exc:
            if temp:
                temp.cleanup()
            s.status = str(exc)
            s.report = json.dumps({"version": 1, "status": "failed", "error": s.status})
            return {"CANCELLED"}
        return {"FINISHED"}


class AGAMA_OT_cancel_game(bpy.types.Operator):
    bl_idname = "agama.cancel_game"
    bl_label = "Cancel preparation"

    def execute(self, ctx):
        stop()
        ctx.window_manager.agama_game.status = iface("Cancelled")
        ctx.window_manager.agama_game.report = json.dumps({"version": 1, "status": "cancelled"})
        return {"FINISHED"}


class AGAMA_OT_copy_game(bpy.types.Operator):
    bl_idname = "agama.copy_game_report"
    bl_label = "Copy Game Ready Validation Report"

    def execute(self, ctx):
        ctx.window_manager.clipboard = ctx.window_manager.agama_game.report
        return {"FINISHED"}


def draw(layout, ctx):
    s = ctx.window_manager.agama_game
    panel = layout.column()
    panel.enabled = active is None
    for prop in ("profile", "budget", "resolution", "density", "tolerance", "pivot", "lods"):
        panel.prop(s, prop)
    if s.lods:
        panel.prop(s, "lod_ratio")
    panel.prop(s, "collision")
    panel.prop(s, "source_uv")
    panel.prop(s, "formats", expand=True)
    panel.prop(s, "directory")
    panel.operator("agama.prepare_game")
    if active:
        layout.operator("agama.cancel_game")
    if s.status:
        layout.label(text=s.status, translate=False)
    if s.result:
        layout.prop(s, "result", text="Package")
    if s.report:
        layout.operator("agama.copy_game_report")
