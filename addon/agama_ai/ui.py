"""Viewport UI. Only the main thread applies plans to their originating scene."""

from dataclasses import dataclass, field
import json
import textwrap
import time
from uuid import uuid4

import bpy
from bpy.app.translations import pgettext_iface as iface
from bpy.app.handlers import persistent

from . import agent_contract as ac
from .diagnostics import snapshot, reference_frame, reference_guard
from . import quality
from . import account_ui, game_ui, organic_ui, render_ui
from .agent_engine import apply_batch, inspect_asset, root_for
from .contract import PlanError, fields, integer, number, require
from .execution import execute_plan
from .inspector import planning_summary
from .provider import DEFAULT_PROMPT, DeterministicDemoProvider
from .remote import PlanningProcess, cancel_task, validate_reply
from .transport import ERRORS


@dataclass
class Pending:
    job_id: str
    mode: str
    scene_uid: int
    window_ptr: int
    client: PlanningProcess
    started: float
    payload: bytes | None = None
    asset: str | None = None
    observation: list | None = None
    stamp: str = ""
    token: str = ""
    port: int = 0
    revision: int = 0
    decision: dict | None = None
    targets: list | None = None
    error: str | None = None
    detailed: bool = False
    has_blockout: bool = False
    review_requested: bool = False
    review_stage: str = "detail"
    reviewed_revision: int = 0
    reference: str | None = None
    visual_guard: object = None
    audits: list = field(default_factory=list)
    assessment: dict = field(default_factory=dict)
    visual_review: dict | None = None
    usage: dict = field(default_factory=dict)
    prompt: str = ""
    outcome: str = "running"
    triangle_budget: int | None = None
    presentation: tuple | None = None
    memory: bool = False


_pending = None


def stop_pending(cancel=True):
    global _pending
    if _pending is not None:
        job = _pending
        _pending = None
        job.client.close()
        if cancel and job.asset:
            try:
                cancel_task(job.job_id, job.token, job.port)
            except OSError:
                pass  # The server also expires abandoned tasks.


@persistent
def discard_on_load(_unused):
    stop_pending()
    game_ui.stop()
    render_ui.stop()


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


def show_usage(session, usage):
    cost = usage["estimated_usd"]
    tokens = [str(usage[k]) if usage[k] is not None else "?" for k in ("input_tokens", "output_tokens")]
    session.usage = iface("{seconds:.1f}s · {input}/{output} tokens").format(
        seconds=usage["elapsed_ms"] / 1000, input=tokens[0], output=tokens[1])
    session.cost = (iface("Estimated USD {cost:.6f}").format(cost=cost)
                    if cost is not None else iface("Cost estimate unavailable"))


def review_text(report, revision):
    fields(report, ("revision", "measured", "advisory"))
    require(type(report["revision"]) is int and report["revision"] == revision and revision > 0,
            "Unexpected visual review revision")
    lines = [iface("Visual review · step {step}").format(step=revision)]
    for key, label, maximum in (("measured", "Measured", 64), ("advisory", "Model suggestion", 4)):
        items = report[key]
        require(type(items) is list and len(items) <= maximum, "Invalid findings")
        for item in items:
            fields(item, ("category","view","evidence","recommendation"))
            require(all(type(s) is str and 0 < len(s) <= 200 for s in item.values()), "Invalid finding")
            lines.append(f"{iface(label)} ({item['view']}): {item['evidence']} {item['recommendation']}")
    if len(lines) == 1:
        lines.append(iface("No discrepancies reported for this checkpoint."))
    return "\n".join(lines)


def show_quality(session, job, state):
    job.outcome = state
    latest = job.audits[-1] if job.audits else {}
    remaining = dict(latest.get("retained", quality.assess(job.targets or [], job.observation or [], job.triangle_budget)))
    fit = latest.get("retained_visual", {}).get("front_iou")
    if fit is not None and fit < quality.MIN_FRONT_IOU:
        remaining["reference/front_iou_shortfall"] = quality.MIN_FRONT_IOU - fit
    if job.mode == "agent" and job.assessment.get("request_check") in ("uncertain", "repairable"):
        remaining["request/unresolved"] = 1
    report = {
        "task": job.job_id,
        "prompt": job.prompt,
        "status": state,
        "targets": job.targets,
        "checkpoints": job.audits,
        "remaining": remaining,
        "assessment": job.assessment,
        "visual_review": job.visual_review,
        "usage": job.usage,
    }
    session.quality_json = json.dumps(report, indent=2, ensure_ascii=False)
    verdict = job.assessment.get("request_check", "pending")
    session.quality_summary = iface("Quality · {count} open checks · {repairs} repairs · {verdict}").format(
        count=len(remaining), repairs=job.assessment.get("repairs", 0), verdict=verdict
    )


def agent_step(ctx, session, job, reply):
    require(type(reply) is dict and "assessment" in reply, "Use a Phase 05 development server")
    if job.memory:
        info = reply.pop("memory", None)
        fields(info, ("sources", "archived"))
        integer(0, 3)(info["sources"])
        require(type(info["archived"]) is bool, "Invalid memory acknowledgement")
        session.memory_status = iface("Reviewed strategies retrieved: {count}").format(count=info["sources"])
        if info["archived"]:
            session.memory_key = job.job_id
    result = reply.pop("assessment")
    fields(result, ("repairs", "request_check", "evidence", "followup_usd"))
    integer(0, quality.MAX_REPAIRS)(result["repairs"])
    require(
        result["request_check"] in ("pending", "brief_verified", "supported", "repairable", "uncertain")
        and type(result["evidence"]) is str
        and len(result["evidence"]) <= 200,
        "Invalid request assessment",
    )
    number(0, 1e8)(result["followup_usd"])
    job.assessment = result
    if job.review_requested:
        require(type(reply) is dict and "visual_review" in reply, "Server lacks visual review support")
        report = reply.pop("visual_review")
        if report is not None:
            session.review_text = review_text(report, job.reviewed_revision)
            job.visual_review = report
        elif job.reviewed_revision and reply.get("status") not in ("failed", "cancelled"):
            raise PlanError("missing_review", "Expected a visual review of the submitted images")
    fields(reply, ("version", "job_id", "provider", "status", "revision", "decision", "targets", "error", "usage"))
    require(type(reply["version"]) is int and reply["version"] == 2 and reply["job_id"] == job.job_id,
            "Unexpected agent reply")
    require(reply["provider"] in (("demo",) if job.mode == "brief" else ("openai", "compatible")),
            "Unexpected agent provider")
    usage = reply["usage"]
    fields(usage, ("calls", "input_tokens", "output_tokens", "elapsed_ms", "estimated_usd"))
    integer(0, ac.MAX_ROUNDS)(usage["calls"])
    integer(0, 10000000)(usage["elapsed_ms"])
    for key in ("input_tokens", "output_tokens"):
        if usage[key] is not None or reply["status"] not in ("failed", "cancelled"):
            integer(0, 10000000)(usage[key])
    if usage["estimated_usd"] is not None or reply["status"] not in ("failed", "cancelled"):
        number(0, 100)(usage["estimated_usd"])
    show_usage(session, usage)
    job.usage = usage
    if reply["status"] in ("failed", "cancelled"):
        code = reply["error"]
        require(code is None or type(code) is str and len(code) <= 64, "Invalid agent error")
        show_quality(session,job,code or "cancelled")
        raise PlanError("planning_failed", ERRORS.get(code, code or "Cancelled"))
    integer(1, ac.MAX_ROUNDS)(reply["revision"])
    ac.validate_targets(reply["targets"])
    require(reply["targets"] and (job.targets is None or job.targets == reply["targets"])
            and reply["error"] is None, "Task targets changed")
    if reply["status"] == "completed":
        rows, stamp = inspect_asset(ctx, job.asset)
        require(job.detailed and job.error is None and reply["decision"] is None and job.revision == reply["revision"]
                and job.stamp == stamp and not ac.deviations(job.targets, rows)
                and not quality.assess(job.targets, rows, job.triangle_budget)
                and result["request_check"] == ("brief_verified" if job.mode == "brief" else "supported"),
                "Unverified completion")
        if job.visual_guard:
            require(job.visual_guard(ctx,job.asset)["front_iou"] >= quality.MIN_FRONT_IOU, "Unresolved confirmed visual defect")
        show_quality(session,job,"completed")
        session.status = iface("Completed · {parts} parts · {triangles} triangles").format(
            parts=len(rows), triangles=sum(r["triangles"] for r in rows))
        session.detail = root_for(ctx.scene, job.asset).name
        if job.presentation:
            render_ui.start(ctx, job.asset, job.presentation)
        return False
    require(reply["status"] == "awaiting_blender" and reply["revision"] == job.revision + 1,
            "Unexpected checkpoint revision")
    decision = reply["decision"]
    ac.validate_decision(decision, job.observation)
    ac.check_scope(decision["steps"], reply["targets"])
    stage = decision["stage"]
    require(stage != "finish" and (job.has_blockout or stage in ("blockout", "repair")),
            "Expected an executable modeling stage")
    if job.revision == 0 and not job.has_blockout:
        require(stage == "blockout" and any(s["stage"] == "detail" for s in decision["steps"][1:]),
                "Expected a multistage creation plan")
    require(decision["targets"] == ([] if job.targets else reply["targets"]), "Inconsistent step targets")
    job.targets = reply["targets"]
    job.decision, job.revision, job.error = decision, reply["revision"], None
    if not bpy.ops.agama.apply_plan.poll():
        raise PlanError("context_changed", "Return to Object Mode and submit a new request")
    outcome = bpy.ops.agama.apply_plan('EXEC_DEFAULT', True)
    require(outcome == {'FINISHED'} or job.error is not None, "Checkpoint could not be applied")
    job.has_blockout |= stage == "blockout" and job.error is None
    job.detailed |= stage == "detail" and job.error is None
    session.status = iface("Step {step} · {stage}").format(step=job.revision, stage=iface(stage.title()))
    session.detail = job.error or decision["reason"]
    if not job.error and len(decision["steps"]) > 1:
        session.detail += " " + iface("Next: {goal}").format(goal=decision["steps"][1]["goal"])
    feedback = {"job_id": job.job_id, "revision": job.revision, "observation": job.observation, "error": job.error}
    show_quality(session, job, "running")
    visual = job.audits[-1].get("retained_visual",{})
    if "front_iou" in visual:
        feedback["reference_iou"] = visual["front_iou"]
    if job.review_requested and not job.reviewed_revision and job.error is None and (
        job.review_stage == "first" or stage == "detail"
    ):
        feedback["_render"] = snapshot(ctx, job.asset)
        feedback["images"] = {}
        if job.reference is not None:
            feedback["images"]["reference"] = job.reference
            job.reference = None
        job.reviewed_revision = job.revision
    next_client = PlanningProcess(feedback, job.token, job.port)
    job.client.close()
    job.client, job.decision = next_client, None
    return True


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
        if time.monotonic() - job.started > (ac.MAX_SECONDS if job.asset else 60):
            raise PlanError("timeout", "Planning deadline exceeded")
        if job.client.process.poll() is None:
            return 0.1
        result = job.client.read()
        with ctx.temp_override(window=window):
            if job.mode == "rating":
                fields(result, ("revision",))
                integer(1, 2**31 - 1)(result["revision"])
                session.status = iface("Private experience rated")
                session.memory_key = ""
            elif job.asset:
                if agent_step(ctx, session, job, result):
                    refresh()
                    return 0.1
            else:
                job.payload, usage = validate_reply(result, job.job_id, job.mode)
                show_usage(session, usage)
                if not bpy.ops.agama.apply_plan.poll():
                    raise PlanError("context_changed", "Return to Object Mode and submit a new request")
                bpy.ops.agama.apply_plan('EXEC_DEFAULT', True)
    except (ValueError, RuntimeError, OSError) as exc:
        if job.presentation:
            ctx.window_manager.agama_render.status = str(exc)[:384]
        if job.asset and job.outcome == "running":
            show_quality(session, job, getattr(exc, "code", "execution_failed"))
        session.failed, session.status, session.detail = True, iface("Generation failed"), str(exc)[:160]
    stop_pending(cancel=session.failed)
    refresh()
    return None


class AGAMA_PG_session(bpy.types.PropertyGroup):
    capture: bpy.props.BoolProperty(name="Save this task to private memory", options={"SKIP_SAVE"})
    recall: bpy.props.BoolProperty(name="Use my reviewed strategies and published skills", options={"SKIP_SAVE"})
    category: bpy.props.EnumProperty(
        name="Task category",
        items=[
            (k, k.title(), "") for k in ("furniture", "display", "lighting", "vessel", "mechanical", "other")
        ],
        default="other",
    )
    memory_status: bpy.props.StringProperty(options={"SKIP_SAVE"})
    memory_key: bpy.props.StringProperty(options={"SKIP_SAVE"})
    rating: bpy.props.IntProperty(name="My rating (4–5 approves reuse)", default=3, min=1, max=5)
    game_limit: bpy.props.BoolProperty(name="Model to a triangle budget", options={'SKIP_SAVE'})
    aligned: bpy.props.BoolProperty(name="Enforce aligned front silhouette", options={'SKIP_SAVE'})
    quality_json: bpy.props.StringProperty(options={'SKIP_SAVE'})
    quality_summary: bpy.props.StringProperty(options={'SKIP_SAVE'})
    mode: bpy.props.EnumProperty(name="Planner", items=[
        ('OFFLINE', "Offline demo", "Fixed decorative dagger, no network"),
        ('ORGANIC', "Organic Modeling", "Build local rigged organic studies"),
        ('RENDER', "Render Ready", "Create an editable presentation scene and render"),
        ('GAME', "Game Ready", "Prepare and verify a selected Agama prop for export"),
        ('AGENT', "Autonomous AI", "Plan and refine a prop with the server language model"),
        ('BRIEF', "Dimensional brief", "Test the agent loop with a dimensioned part list"),
        ('LIVE', "Server AI", "Use the configured language model"),
        ('DEMO', "Server demo", "Test the connection with a fixed cube fixture")], options={'SKIP_SAVE'})
    dev_pairing: bpy.props.BoolProperty(name="Development pairing", default=False, options={'SKIP_SAVE'})
    token: bpy.props.StringProperty(name="Pairing token", subtype='PASSWORD', maxlen=128, options={'SKIP_SAVE'})
    port: bpy.props.IntProperty(name="Local port", default=8765, min=1, max=65535, options={'SKIP_SAVE'})
    share: bpy.props.BoolProperty(name="Include active mesh metrics", default=False, options={'SKIP_SAVE'})
    refine: bpy.props.BoolProperty(name="Edit active Agama asset", default=False, options={'SKIP_SAVE'})
    visual: bpy.props.BoolProperty(name="Share diagnostic images for this task", options={'SKIP_SAVE'})
    review_stage: bpy.props.EnumProperty(name="Review after", items=[
        ('detail', "Detailing", "Inspect the first successful detail pass"),
        ('first', "First batch", "Inspect the earliest successful checkpoint")], options={'SKIP_SAVE'})
    reference_path: bpy.props.StringProperty(name="Optional reference PNG", subtype='FILE_PATH', options={'SKIP_SAVE'})
    review_text: bpy.props.StringProperty(options={'SKIP_SAVE'})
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
        session.quality_json = session.quality_summary = ""
        session.review_text = ""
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
                and not game_ui.active and not render_ui.active
                and (context.window_manager.agama_session.mode in ('LIVE','DEMO','BRIEF','AGENT')
                     or (context.window_manager.agama_session.mode == 'RENDER'
                         and context.window_manager.agama_render.source in ('BRIEF', 'AGENT'))))

    def execute(self, context):
        global _pending
        session = context.window_manager.agama_session
        session.usage = session.cost = session.detail = ""
        session.quality_json = session.quality_summary = ""
        session.review_text = ""
        try:
            if not bpy.app.online_access:
                raise ValueError("Enable Allow Online Access in Blender Preferences")
            if not session.prompt.strip():
                raise ValueError("Enter a modeling prompt")
            token = account_ui.credential(session)
            if not (24 <= len(token) <= 128 and token.isascii() and token.isalnum()):
                raise ValueError("Connect your account or enter the development pairing token")
            key = uuid4().hex
            presenting = session.mode == "RENDER"
            mode = (context.window_manager.agama_render.source if presenting else session.mode).lower()
            editing = session.refine and not presenting
            asset, rows, stamp = None, None, ""
            review = mode in ("agent", "brief") and session.visual and not presenting
            reference = None
            guard = None
            if mode in ("agent", "brief"):
                asset = key
                if editing:
                    obj = context.active_object
                    asset = obj.get("agama_job") if obj is not None else None
                    require(isinstance(asset, str) and root_for(context.scene, asset) is not None
                            and obj in root_for(context.scene, asset).all_objects[:], "Select an Agama asset part")
                rows, stamp = inspect_asset(context, asset)
                require(bool(rows) == editing, "Unexpected asset scope")
                request = {"job_id": key, "mode": mode, "prompt": session.prompt,
                           "editing": editing, "observation": rows, "quality":True}
                if not presenting and (session.capture or session.recall):
                    request["memory"] = {
                        "version": 1,
                        "category": session.category,
                        "recall": session.recall,
                        "capture": session.capture,
                    }
                if session.game_limit and not presenting:
                    request["triangle_budget"] = context.window_manager.agama_game.budget
                if review:
                    request["review_requested"] = True
                    request["review_stage"] = session.review_stage
                    if session.reference_path:
                        reference = reference_frame(session.reference_path)
                    if session.aligned:
                        require(reference, "Select a front reference first")
                        guard = reference_guard(reference)
            else:
                request = {"job_id": key, "mode": mode, "prompt": session.prompt,
                           "inspection": planning_summary(context.active_object) if session.share else []}
            client = PlanningProcess(request, token, session.port)
            _pending = Pending(
                key,
                mode,
                context.scene.session_uid,
                context.window.as_pointer(),
                client,
                time.monotonic(),
                asset=asset,
                observation=rows,
                stamp=stamp,
                token=token,
                port=session.port,
                has_blockout=bool(rows),
                prompt=session.prompt,
                memory="memory" in request,
                triangle_budget=request.get("triangle_budget"),
                review_requested=review,
                review_stage=session.review_stage,
                reference=reference,
                visual_guard=guard,
            )
            session.capture = session.recall = False
            session.memory_key = session.memory_status = ""
            session.visual = False
            session.aligned = False
            if not bpy.app.timers.is_registered(poll_result):
                bpy.app.timers.register(poll_result, first_interval=0.1)
        except (ValueError, OSError, RuntimeError) as exc:
            stop_pending()
            session.failed, session.status, session.detail = True, iface("Generation failed"), iface(str(exc))
            return {'CANCELLED'}
        session.failed, session.status = False, iface("Waiting for the local server")
        return {'FINISHED'}


class AGAMA_OT_rate(bpy.types.Operator):
    bl_idname = "agama.rate_experience"
    bl_label = "Rate private experience"

    @classmethod
    def poll(cls, ctx):
        return bool(not _pending and ctx.window_manager.agama_session.memory_key and bpy.app.online_access)

    def execute(self, ctx):
        global _pending
        s = ctx.window_manager.agama_session
        try:
            client = PlanningProcess({"job_id": s.memory_key, "_rating": s.rating}, account_ui.credential(s), s.port)
            _pending = Pending(
                s.memory_key,
                "rating",
                ctx.scene.session_uid,
                ctx.window.as_pointer(),
                client,
                time.monotonic(),
            )
            if not bpy.app.timers.is_registered(poll_result):
                bpy.app.timers.register(poll_result, first_interval=0.1)
            s.failed = False
        except (OSError, ValueError) as exc:
            s.status = str(exc)
            return {"CANCELLED"}
        return {"FINISHED"}


class AGAMA_OT_cancel(bpy.types.Operator):
    bl_idname = "agama.cancel_plan"
    bl_label = "Cancel"

    def execute(self, context):
        if _pending and _pending.asset:
            show_quality(context.window_manager.agama_session,_pending,"cancelled")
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
        return bool(_pending and (_pending.payload or _pending.decision) and context.mode == 'OBJECT' and context.scene.is_editable
                    and context.scene.session_uid == _pending.scene_uid)

    def execute(self, context):
        if _pending.asset:
            job = _pending
            audit = {"revision":job.revision,"stage":job.decision["stage"],"plan":job.decision["steps"],
                     "commands":job.decision["commands"]}
            job.observation, job.stamp, job.error = apply_batch(
                context, job.asset, job.job_id, job.revision, job.decision, job.stamp,
                targets=job.targets, audit=audit, visual=job.visual_guard, triangle_budget=job.triangle_budget)
            job.audits.append(audit)
            return {'CANCELLED'} if job.error else {'FINISHED'}
        result = execute_plan(context, _pending.job_id, _pending.payload)
        try:
            show_result(context.window_manager.agama_session, result)
        except PlanError as exc:
            session = context.window_manager.agama_session
            session.failed, session.status, session.detail = True, iface("Generation failed"), str(exc)
            return {'CANCELLED'}
        return {'FINISHED'}


class AGAMA_OT_copy_quality(bpy.types.Operator):
    bl_idname = "agama.copy_quality"
    bl_label = "Copy quality report"

    def execute(self, context):
        context.window_manager.clipboard = context.window_manager.agama_session.quality_json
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
        controls.enabled = _pending is None and game_ui.active is None and render_ui.active is None
        controls.prop(session, "mode")
        if session.mode == 'ORGANIC':
            organic_ui.draw(controls, context)
            return
        if session.mode == 'RENDER':
            render_ui.draw(layout,context)
            return
        if session.mode == 'GAME':
            game_ui.draw(layout,context)
            return
        if session.mode == 'OFFLINE':
            controls.label(text="Fixed asset: fantasy dagger")
        else:
            account_ui.draw(controls, session)
            if session.mode in ('BRIEF', 'AGENT'):
                controls.prop(session, "refine")
                controls.prop(session,"game_limit")
                if session.game_limit:
                    controls.prop(context.window_manager.agama_game,"budget")
                controls.prop(session, "capture")
                controls.prop(session, "recall")
                if session.capture or session.recall:
                    controls.prop(session, "category")
                if session.capture:
                    controls.label(text="Stores tool arguments, checks, cost and timing")
                if session.recall and session.mode == "AGENT":
                    controls.label(text="Shares abstract strategies with the model")
                if session.memory_key:
                    controls.prop(session, "rating")
                    controls.operator("agama.rate_experience")
                if session.memory_status:
                    controls.label(text=session.memory_status, translate=False)
                controls.prop(session, "visual")
                if session.visual:
                    controls.prop(session, "review_stage")
                    controls.prop(session, "reference_path")
                    if session.reference_path:
                        controls.prop(session, "aligned")
                    controls.label(text="Shares 4 asset views and the selected PNG")
                    controls.label(text="Recipient: configured AI provider" if session.mode == 'AGENT'
                                   else "Recipient: paired local demo server")
                controls.label(text="Shares part IDs and geometry metrics")
                if session.mode == 'BRIEF':
                    controls.label(text="Local dimensional solver")
            else:
                controls.prop(session, "share")
            if session.mode == 'DEMO':
                controls.label(text="Server fixture: inset cube")
            elif session.mode != 'BRIEF':
                controls.label(text="Sends prompt to the model provider")
            if session.share and session.mode in ('DEMO', 'LIVE'):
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
            if session.quality_json:
                box.label(text=session.quality_summary, translate=False)
                box.operator("agama.copy_quality")
            for entry in session.review_text.splitlines():
                for line in textwrap.wrap(entry, width=max(16, int(context.region.width / 8) - 7)):
                    box.label(text=line, translate=False)


CLASSES = (
    account_ui.AGAMA_OT_connect,
    account_ui.AGAMA_OT_disconnect,
    *organic_ui.CLASSES,
    *render_ui.CLASSES,
    game_ui.AGAMA_PG_game,
    game_ui.AGAMA_OT_game,
    game_ui.AGAMA_OT_cancel_game,
    game_ui.AGAMA_OT_copy_game,
    AGAMA_PG_session,
    AGAMA_OT_rate,
    AGAMA_OT_generate,
    AGAMA_OT_request,
    AGAMA_OT_cancel,
    AGAMA_OT_apply,
    AGAMA_OT_copy_quality,
    AGAMA_PT_modeling,
)


def register():
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.WindowManager.agama_session = bpy.props.PointerProperty(type=AGAMA_PG_session)
    bpy.types.WindowManager.agama_game = bpy.props.PointerProperty(type=game_ui.AGAMA_PG_game)
    bpy.types.WindowManager.agama_organic = bpy.props.PointerProperty(type=organic_ui.AGAMA_PG_organic)
    bpy.types.WindowManager.agama_render = bpy.props.PointerProperty(type=render_ui.AGAMA_PG_render)
    bpy.app.handlers.load_pre.append(discard_on_load)


def unregister():
    account_ui.stop()
    stop_pending()
    game_ui.stop()
    render_ui.stop()
    if bpy.app.timers.is_registered(game_ui.poll):
        bpy.app.timers.unregister(game_ui.poll)
    if bpy.app.timers.is_registered(render_ui.poll):
        bpy.app.timers.unregister(render_ui.poll)
    del bpy.types.WindowManager.agama_organic
    del bpy.types.WindowManager.agama_render
    del bpy.types.WindowManager.agama_game
    if bpy.app.timers.is_registered(poll_result):
        bpy.app.timers.unregister(poll_result)
    bpy.app.handlers.load_pre.remove(discard_on_load)
    del bpy.types.WindowManager.agama_session
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
