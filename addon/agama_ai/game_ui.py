"""Offline Game Ready mode. Only numeric asset data reaches the isolated Blender worker."""

import hashlib
import json
from pathlib import Path
import tempfile
import time
from uuid import uuid4

import bpy
from bpy.app.translations import pgettext_iface as iface

from .agent_engine import root_for
from .asset_snapshot import snapshot
from .contract import require
from .offline_worker import launch, Task


active = None


def stop():
    global active
    job, active = active, None
    if job:
        job.close()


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
            proc = launch(work, Path(__file__).with_name("game_worker.py"))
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
