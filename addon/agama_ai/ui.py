"""Viewport UI. Only the main thread applies plans to their originating scene."""

from dataclasses import dataclass
import textwrap
import time
from uuid import uuid4

import bpy
from bpy.app.translations import pgettext_iface as iface
from bpy.app.handlers import persistent

from .contract import PlanError
from .execution import execute_plan
from .inspector import planning_summary
from .provider import DEFAULT_PROMPT, DeterministicDemoProvider
from .remote import PlanningProcess, validate_reply


@dataclass
class Pending:
    job_id: str
    mode: str
    scene_uid: int
    window_ptr: int
    client: PlanningProcess
    started: float
    payload: bytes | None = None


_pending = None


def stop_pending():
    global _pending
    if _pending is not None:
        _pending.client.close()
        _pending = None


@persistent
def discard_on_load(_unused):
    stop_pending()


def refresh():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def show_result(session, result):
    if result["status"] == "already_applied":
        session.status, session.detail = iface("Already applied"), result["collection"]
        return
    if result["status"] == "error":
        error = result["error"]
        raise PlanError(error["code"], error["message"], error["step"])
    count = len(result["objects"])
    triangles = sum(obj["evaluated"]["triangles"] for obj in result["objects"])
    session.status = iface("{objects} objects · {triangles} triangles").format(
        objects=count, triangles=triangles)
    session.detail = result["collection"]


def poll_result():
    job = _pending
    if job is None:
        return None
    ctx = bpy.context
    session = ctx.window_manager.agama_session
    try:
        window = next((w for w in ctx.window_manager.windows if w.as_pointer() == job.window_ptr), None)
        if not window or window.scene.session_uid != job.scene_uid or not bpy.app.online_access:
            raise PlanError("context_changed", "Planning cancelled because the scene or online access changed")
        if time.monotonic() - job.started > 60:
            raise PlanError("timeout", "Planning deadline exceeded")
        if job.client.process.poll() is None:
            return 0.1
        result = job.client.read()
        job.payload, usage = validate_reply(result, job.job_id, job.mode)
        cost = usage["estimated_usd"]
        tokens = [str(usage[k]) if usage[k] is not None else "?" for k in ("input_tokens", "output_tokens")]
        session.usage = iface("{seconds:.1f}s · {input}/{output} tokens").format(
            seconds=usage["elapsed_ms"] / 1000, input=tokens[0], output=tokens[1])
        session.cost = (iface("Estimated USD {cost:.6f}").format(cost=cost)
                        if cost is not None else iface("Cost estimate unavailable"))
        with ctx.temp_override(window=window):
            if not bpy.ops.agama.apply_plan.poll():
                raise PlanError("context_changed", "Return to Object Mode and submit a new request")
            bpy.ops.agama.apply_plan('EXEC_DEFAULT', True)
    except (ValueError, RuntimeError, OSError) as exc:
        session.failed, session.status, session.detail = True, iface("Generation failed"), str(exc)[:160]
    stop_pending()
    refresh()
    return None


class AGAMA_PG_session(bpy.types.PropertyGroup):
    mode: bpy.props.EnumProperty(name="Planner", items=[
        ('OFFLINE', "Offline demo", "Fixed decorative dagger, no network"),
        ('LIVE', "Server AI", "Use the configured language model"),
        ('DEMO', "Server demo", "Test the connection with a fixed cube fixture")], options={'SKIP_SAVE'})
    token: bpy.props.StringProperty(name="Pairing token", subtype='PASSWORD', maxlen=128, options={'SKIP_SAVE'})
    port: bpy.props.IntProperty(name="Local port", default=8765, min=1, max=65535, options={'SKIP_SAVE'})
    share: bpy.props.BoolProperty(name="Include active mesh metrics", default=False, options={'SKIP_SAVE'})
    usage: bpy.props.StringProperty(options={'SKIP_SAVE'})
    cost: bpy.props.StringProperty(options={'SKIP_SAVE'})
    prompt: bpy.props.StringProperty(name="Prompt", default=DEFAULT_PROMPT, maxlen=512,
                                     options={'SKIP_SAVE'})
    status: bpy.props.StringProperty(options={'SKIP_SAVE'})
    detail: bpy.props.StringProperty(options={'SKIP_SAVE'})
    failed: bpy.props.BoolProperty(options={'SKIP_SAVE'})


class AGAMA_OT_generate(bpy.types.Operator):
    bl_idname = "agama.generate"
    bl_label = "Generate"
    bl_description = "Create an editable asset with the offline demo"
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return (_pending is None and context.mode == 'OBJECT' and context.scene is not None
                and context.scene.is_editable and context.window_manager.agama_session.mode == 'OFFLINE')

    def execute(self, context):
        session = context.window_manager.agama_session
        session.status = iface("Generating demo")
        session.detail = ""
        session.usage = session.cost = ""
        session.failed = False
        try:
            payload = DeterministicDemoProvider().plan(session.prompt)
            result = execute_plan(context, uuid4().hex, payload)
            show_result(session, result)
        except PlanError as exc:
            session.failed = True
            session.status = iface("Generation failed")
            session.detail = iface(str(exc))
            self.report({'WARNING'}, session.detail)
            return {'CANCELLED'}
        self.report({'INFO'}, session.status)
        return {'FINISHED'}


class AGAMA_OT_request(bpy.types.Operator):
    bl_idname = "agama.request_plan"
    bl_label = "Send and Generate"
    bl_description = "Send the prompt and selected metrics to the local server and its configured provider"

    @classmethod
    def poll(cls, context):
        return (_pending is None and context.window and context.mode == 'OBJECT' and context.scene.is_editable
                and context.window_manager.agama_session.mode != 'OFFLINE')

    def execute(self, context):
        global _pending
        session = context.window_manager.agama_session
        session.usage = session.cost = session.detail = ""
        try:
            if not bpy.app.online_access:
                raise ValueError("Enable Allow Online Access in Blender Preferences")
            if not session.prompt.strip():
                raise ValueError("Enter a modeling prompt")
            if not (32 <= len(session.token) <= 128 and session.token.isascii() and session.token.isalnum()):
                raise ValueError("Enter the development server pairing token")
            key = uuid4().hex
            mode = "live" if session.mode == 'LIVE' else "demo"
            request = {"job_id": key, "mode": mode, "prompt": session.prompt,
                       "inspection": planning_summary(context.active_object) if session.share else []}
            client = PlanningProcess(request, session.token, session.port)
            _pending = Pending(key, mode, context.scene.session_uid, context.window.as_pointer(),
                               client, time.monotonic())
            if not bpy.app.timers.is_registered(poll_result):
                bpy.app.timers.register(poll_result, first_interval=0.1)
        except (ValueError, OSError, RuntimeError) as exc:
            stop_pending()
            session.failed, session.status, session.detail = True, iface("Generation failed"), iface(str(exc))
            return {'CANCELLED'}
        session.failed, session.status = False, iface("Waiting for the local server")
        return {'FINISHED'}


class AGAMA_OT_cancel(bpy.types.Operator):
    bl_idname = "agama.cancel_plan"
    bl_label = "Cancel"

    def execute(self, context):
        stop_pending()
        context.window_manager.agama_session.status = iface("Cancelled")
        refresh()
        return {'FINISHED'}


class AGAMA_OT_apply(bpy.types.Operator):
    bl_idname = "agama.apply_plan"
    bl_label = "Apply Agama AI Plan"
    bl_options = {'INTERNAL', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return bool(_pending and _pending.payload and context.mode == 'OBJECT' and context.scene.is_editable
                    and context.scene.session_uid == _pending.scene_uid)

    def execute(self, context):
        result = execute_plan(context, _pending.job_id, _pending.payload)
        try:
            show_result(context.window_manager.agama_session, result)
        except PlanError as exc:
            session = context.window_manager.agama_session
            session.failed, session.status, session.detail = True, iface("Generation failed"), str(exc)
            return {'CANCELLED'}
        return {'FINISHED'}


class AGAMA_PT_modeling(bpy.types.Panel):
    bl_idname = "AGAMA_PT_modeling"
    bl_label = "Agama AI"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = "Agama AI"

    def draw(self, context):
        layout = self.layout
        session = context.window_manager.agama_session
        controls = layout.column()
        controls.enabled = _pending is None
        controls.prop(session, "mode")
        if session.mode == 'OFFLINE':
            controls.label(text="Fixed asset: fantasy dagger")
        else:
            controls.prop(session, "port")
            controls.prop(session, "token")
            controls.prop(session, "share")
            if session.mode == 'DEMO':
                controls.label(text="Server fixture: inset cube")
            else:
                controls.label(text="Sends prompt to the model provider")
            if session.share:
                controls.label(text="Shares counts and dimensions")
        controls.prop(session, "prompt")
        controls.operator("agama.generate" if session.mode == 'OFFLINE' else "agama.request_plan", icon='MESH_DATA')
        if _pending:
            layout.operator("agama.cancel_plan")
        if context.mode != 'OBJECT':
            layout.label(text="Switch to Object Mode to generate.")
        if session.status:
            box = layout.box()
            box.label(text=session.status, icon='ERROR' if session.failed else 'INFO', translate=False)
            for line in textwrap.wrap(session.detail, width=max(16, int(context.region.width / 8) - 7)):
                box.label(text=line, translate=False)
            if session.usage:
                box.label(text=session.usage, translate=False)
                box.label(text=session.cost, translate=False)


CLASSES = (AGAMA_PG_session, AGAMA_OT_generate, AGAMA_OT_request, AGAMA_OT_cancel,
           AGAMA_OT_apply, AGAMA_PT_modeling)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.agama_session = bpy.props.PointerProperty(type=AGAMA_PG_session)
    bpy.app.handlers.load_pre.append(discard_on_load)


def unregister():
    stop_pending()
    if bpy.app.timers.is_registered(poll_result):
        bpy.app.timers.unregister(poll_result)
    bpy.app.handlers.load_pre.remove(discard_on_load)
    del bpy.types.WindowManager.agama_session
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
