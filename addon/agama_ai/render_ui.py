"""Render Ready controls. The active document supplies only the chosen asset snapshot."""

from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import tempfile
import time
from uuid import uuid4

import bpy
from bpy.app.translations import pgettext_iface as iface

from .agent_engine import root_for
from .contract import require
from .asset_snapshot import snapshot
from .offline_worker import launch, Task
from .render_config import (
    FINISHES,
    PRESET_KEYS,
    STYLES,
    radiance_size,
    validate,
)


@dataclass
class RenderTask(Task):
    seconds: int


active = None


def options(settings):
    values = {key: getattr(settings, key) for key in PRESET_KEYS}
    validate(values)
    return values


def selection(ctx):
    obj = ctx.active_object
    asset = obj.get("agama_job") if obj else None
    root = root_for(ctx.scene, asset) if isinstance(asset, str) else None
    require(root and obj in root.all_objects[:], "Select a part of an Agama asset")
    return asset


def settings_for_run(s):
    cfg = options(s)
    require(s.directory, "Choose an existing output directory")
    parent = Path(bpy.path.abspath(s.directory)).resolve()
    require(parent.is_dir(), "Choose an existing output directory")
    data, credit = None, ""
    if s.hdri:
        credit = s.credit.strip()
        require(
            s.embed and credit,
            "Confirm embedding rights and enter the HDRI credit and license",
        )
        path = Path(bpy.path.abspath(s.hdri))
        require(
            path.suffix.lower() == ".hdr" and path.is_file(),
            "Choose a local Radiance .hdr panorama",
        )
        with path.open("rb") as source:
            data = source.read(32 * 1024**2 + 1)
        radiance_size(data)
    return parent, cfg, data, credit


def start(ctx, asset, intent):
    global active
    parent, cfg, data, credit = intent
    raw = snapshot(ctx, asset)
    temp = tempfile.TemporaryDirectory(dir=parent, prefix=".agama-render-")
    work = Path(temp.name)
    try:
        if data:
            (work / "environment.hdr").write_bytes(data)
        (work / "input.json").write_bytes(
            b'{"parts":'
            + raw
            + b',"options":'
            + json.dumps(cfg).encode()
            + b',"credit":'
            + json.dumps(credit).encode()
            + b"}"
        )
        proc = launch(work, Path(__file__).with_name("render_worker.py"))
        active = RenderTask(
            proc,
            temp,
            parent / ("Agama_Render_" + uuid4().hex),
            asset,
            hashlib.sha256(raw).digest(),
            ctx.scene.session_uid,
            time.monotonic(),
            cfg["seconds"],
        )
        ctx.window_manager.agama_render.status = iface("Preparing presentation")
        if not bpy.app.timers.is_registered(poll):
            bpy.app.timers.register(poll, first_interval=0.2)
    except Exception:
        if active:
            stop()
        else:
            temp.cleanup()
        raise


def stop():
    global active
    job, active = active, None
    if job:
        job.close()


def poll():
    from .ui import refresh

    job = active
    if not job:
        return None
    s = bpy.context.window_manager.agama_render
    work = Path(job.temp.name)
    try:
        require(
            time.monotonic() - job.started < job.seconds,
            "Presentation exceeded the time limit",
        )
        require(bpy.context.scene.session_uid == job.scene_id, "Active scene changed")
        if job.process.poll() is None:
            if (work / "progress").is_file():
                s.status = iface((work / "progress").read_text(encoding="utf-8"))
            refresh()
            return 0.25
        require(
            (work / "result.json").is_file(),
            "Render worker stopped. Check engine availability and memory",
        )
        report = json.loads((work / "result.json").read_bytes())
        require(
            job.process.returncode == 0 and report["status"] == "completed",
            report.get("error", "Presentation failed"),
        )
        require(
            hashlib.sha256(snapshot(bpy.context, job.asset)).digest() == job.digest,
            "Source asset changed",
        )
        require(not job.dest.exists(), "Destination already exists")
        (work / "package").rename(job.dest)
        s.result = str(job.dest)
        review = report["review"]
        s.status = iface("Presentation saved")
        s.summary = iface("Subject in frame: {before:.0%} to {after:.0%}").format(
            before=review["before"]["extent"], after=review["retained"]["extent"]
        )
    except (ValueError, RuntimeError, OSError) as exc:
        s.status = str(exc)[:400]
    stop()
    refresh()
    return None


def enum(values):
    return [(value, value.title(), "") for value in values]


def reset_hdri_consent(settings, _context):
    settings.embed = False
    settings.credit = ""


class AGAMA_PG_render(bpy.types.PropertyGroup):
    source: bpy.props.EnumProperty(
        name="Subject",
        items=[
            ("SELECTED", "Selected Agama asset", "Present an existing model offline"),
            (
                "BRIEF",
                "Create from dimensional brief",
                "Paired local development solver",
            ),
            (
                "AGENT",
                "Create with Autonomous AI",
                "Send a modeling prompt and part measurements to the configured provider",
            ),
        ],
    )
    style: bpy.props.EnumProperty(name="Lighting and composition", items=enum(STYLES))
    finish: bpy.props.EnumProperty(name="Surface finish", items=enum(FINISHES))
    engine: bpy.props.EnumProperty(
        name="Engine",
        items=[("CYCLES", "Cycles (CPU)", ""), ("BLENDER_EEVEE_NEXT", "EEVEE", "")],
    )
    width: bpy.props.IntProperty(name="Width", default=960, min=64, max=2048)
    height: bpy.props.IntProperty(name="Height", default=720, min=64, max=2048)
    samples: bpy.props.IntProperty(name="Render samples", default=24, min=1, max=128)
    frames: bpy.props.IntProperty(
        name="Turntable frames (1 for still)", default=1, min=1, max=96
    )
    detail: bpy.props.IntProperty(
        name="Highlight bevel segments", default=2, min=0, max=3
    )
    subdivision: bpy.props.IntProperty(
        name="Surface subdivision", default=1, min=0, max=2
    )
    micro: bpy.props.FloatProperty(name="Surface grain", default=0.45, min=0.0, max=1.0)
    fstop: bpy.props.FloatProperty(
        name="Aperture f-stop (0 for sharp focus)", default=0, min=0, max=32
    )
    power: bpy.props.FloatProperty(
        name="Studio light multiplier", default=1, min=0.1, max=4
    )
    seconds: bpy.props.IntProperty(
        name="Render time limit (seconds)", default=600, min=30, max=1800
    )
    hdri: bpy.props.StringProperty(
        name="Optional local HDRI", subtype="FILE_PATH", options={"SKIP_SAVE"}, update=reset_hdri_consent
    )
    credit: bpy.props.StringProperty(
        name="HDRI author and license", maxlen=256, options={"SKIP_SAVE"}
    )
    embed: bpy.props.BoolProperty(
        name="I have permission to embed this HDRI in the .blend", options={"SKIP_SAVE"}
    )
    directory: bpy.props.StringProperty(
        name="Output directory", subtype="DIR_PATH", options={"SKIP_SAVE"}
    )
    preset: bpy.props.StringProperty(name="Preset name", maxlen=48)
    status: bpy.props.StringProperty(options={"SKIP_SAVE"})
    advanced: bpy.props.BoolProperty(name="Surface, optics and presets", options={"SKIP_SAVE"})
    summary: bpy.props.StringProperty(options={"SKIP_SAVE"})
    result: bpy.props.StringProperty(options={"SKIP_SAVE"})


class AGAMA_OT_render_preset(bpy.types.Operator):
    bl_idname = "agama.render_preset"
    bl_label = "Presentation preset"
    action: bpy.props.EnumProperty(items=enum(("SAVE", "LOAD")))

    def execute(self, ctx):
        s = ctx.window_manager.agama_render
        try:
            name = s.preset.strip()
            require(name, "Enter a preset name")
            path = (
                Path(bpy.utils.extension_path_user(__package__, create=True))
                / "render-presets-v1.json"
            )
            require(
                not path.exists() or path.stat().st_size <= 131072,
                "Preset library exceeds its limit",
            )
            library = json.loads(path.read_bytes()) if path.exists() else {}
            require(type(library) is dict, "Invalid preset library")
            if self.action == "SAVE":
                require(name not in library, "Choose a new preset name")
                require(len(library) < 128, "Preset library is full")
                library[name] = options(s)
                with tempfile.NamedTemporaryFile(
                    mode="w", dir=path.parent, delete=False, encoding="utf-8"
                ) as f:
                    json.dump(library, f)
                try:
                    Path(f.name).replace(path)
                finally:
                    Path(f.name).unlink(missing_ok=True)
            else:
                require(name in library, "Unknown preset name")
                cfg = library[name]
                validate(cfg)
                for key, value in cfg.items():
                    setattr(s, key, value)
            s.status = iface(
                "Preset saved" if self.action == "SAVE" else "Preset loaded"
            )
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            s.status = str(exc)
            return {"CANCELLED"}
        return {"FINISHED"}


class AGAMA_OT_present(bpy.types.Operator):
    bl_idname = "agama.present"
    bl_label = "Create presentation"

    @classmethod
    def poll(cls, ctx):
        from . import ui

        return (
            ctx.mode == "OBJECT"
            and not active
            and not ui._pending
            and not ui.game_ui.active
            and ctx.window_manager.agama_session.mode == "RENDER"
        )

    def execute(self, ctx):
        s = ctx.window_manager.agama_render
        s.status = s.summary = s.result = ""
        try:
            intent = settings_for_run(s)
            if s.source == "SELECTED":
                start(ctx, selection(ctx), intent)
            else:
                from . import ui

                if bpy.ops.agama.request_plan() != {"FINISHED"}:
                    raise ValueError(ctx.window_manager.agama_session.detail)
                ui._pending.presentation = intent
                s.status = iface("Creating presentation subject")
        except (ValueError, RuntimeError, OSError) as exc:
            s.status = str(exc)
            return {"CANCELLED"}
        return {"FINISHED"}


class AGAMA_OT_cancel_render(bpy.types.Operator):
    bl_idname = "agama.cancel_render"
    bl_label = "Cancel presentation"

    def execute(self, ctx):
        from . import ui

        if ui._pending and ui._pending.presentation:
            bpy.ops.agama.cancel_plan()
        stop()
        ctx.window_manager.agama_render.status = iface("Cancelled")
        return {"FINISHED"}


CLASSES = (
    AGAMA_PG_render,
    AGAMA_OT_render_preset,
    AGAMA_OT_present,
    AGAMA_OT_cancel_render,
)


def draw(layout, ctx):
    from . import ui

    s = ctx.window_manager.agama_render
    session = ctx.window_manager.agama_session
    panel = layout.column()
    panel.enabled = active is None and ui._pending is None
    panel.prop(s, "source")
    if s.source != "SELECTED":
        for key in ("port", "token", "prompt"):
            panel.prop(session, key)
        panel.label(
            text="Shares prompt and part metrics with configured AI"
            if s.source == "AGENT"
            else "Local dimensional solver"
        )
    for key in ("style", "finish", "engine"):
        panel.prop(s, key)
    row = panel.row(align=True)
    row.prop(s, "width")
    row.prop(s, "height")
    for key in ("samples", "frames", "seconds"):
        panel.prop(s, key)
    panel.prop(s, "advanced", toggle=True)
    if s.advanced:
        for key in ("detail", "subdivision", "micro", "fstop", "power", "hdri"):
            panel.prop(s, key)
        if s.hdri:
            panel.prop(s, "credit")
            panel.prop(s, "embed")
        panel.prop(s, "preset")
        row = panel.row(align=True)
        row.operator("agama.render_preset", text="Save preset").action = "SAVE"
        row.operator("agama.render_preset", text="Load preset").action = "LOAD"
    panel.prop(s, "directory")
    panel.operator("agama.present")
    if ui._pending or active:
        layout.operator("agama.cancel_render")
    if s.source != "SELECTED" and session.status:
        layout.label(text=session.status, translate=False)
        if session.usage:
            layout.label(text=session.usage, translate=False)
            layout.label(text=session.cost, translate=False)
    if s.status:
        layout.label(text=s.status, translate=False)
    if s.result:
        layout.label(text=s.summary, translate=False)
        layout.prop(s, "result", text="Presentation folder")
