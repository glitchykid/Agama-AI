"""Bounded task state machine. Only Blender feedback advances an issued tool batch."""

import asyncio
from dataclasses import dataclass, field
import hashlib
import json
import re
import time

from fastapi import HTTPException, Request

from contracts.v1.contract import PlanError, decode_json, fields, integer, require
from contracts.v2.agent_contract import (
    MAX_MESSAGE,
    MAX_ROUNDS,
    MAX_SECONDS,
    check_scope,
    deviations,
    observations,
    validate_decision,
)
from .skills import compose
from .providers import ProviderError
from .task_planner import decide
from .request_review import check_request
from . import vision, memory_api
from .experience import checkpoint
from contracts.v2 import quality

MAX_ESTIMATED_USD = 0.20
MAX_FOLLOWUP_USD = 0.08


@dataclass
class AgentTask:
    digest: bytes
    prompt: str
    initial: list
    editing: bool
    observation: list
    started: float = field(default_factory=time.monotonic)
    finished: float | None = None
    state: str = "planning"
    revision: int = 0
    calls: int = 0
    targets: list = field(default_factory=list)
    history: list = field(default_factory=list)
    decision: dict | None = None
    work_plan: list = field(default_factory=list)
    detailed: bool = False
    last_ack: bytes | None = None
    last_commands: list = field(default_factory=list)
    last_error: str | None = None
    error: str | None = None
    task: asyncio.Task | None = None
    usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0
    usage_known: bool = True
    review_requested: bool = False
    review_stage: str = "first"
    review: dict | None = None
    quality_requested: bool = False
    triangle_budget: int | None = None
    repairs: int = 0
    followup_usd: float = 0.0
    fit: float | None = None
    request_check: str = "pending"
    request_evidence: str = ""
    checked_revision: int = -1
    category: str = ""
    recall: bool = False
    capture: bool = False
    archived: bool = False
    reported_models: set = field(default_factory=set)
    skills: dict = field(default_factory=dict)
    skill_sources: set = field(default_factory=set)
    skill_applications: list = field(default_factory=list)
    strategies: list = field(default_factory=list)
    sources: list = field(default_factory=list)
    trace: list = field(default_factory=list)
    provider: object = field(default=None, repr=False)

    def stop(self, state, error=None):
        self.state, self.finished, self.error = state, time.monotonic(), error
        self.decision = None

    def snapshot(self, key, cfg):
        return {
            "version": 2,
            **(
                {"memory": {"sources": len(self.sources), "archived": self.archived}} if self.category else {}
            ),
            **(
                {
                    "assessment": {
                        "repairs": self.repairs,
                        "request_check": self.request_check,
                        "evidence": self.request_evidence,
                        "followup_usd": self.followup_usd,
                    }
                }
                if self.quality_requested
                else {}
            ),
            **({"visual_review": self.review} if self.review_requested else {}),
            "job_id": key,
            "status": self.state,
            "revision": self.revision,
            "decision": self.decision,
            "targets": self.targets,
            "error": self.error,
            "provider": cfg.provider,
            "usage": {
                "calls": self.calls,
                "input_tokens": self.input_tokens if self.usage_known else None,
                "output_tokens": self.output_tokens if self.usage_known else None,
                "estimated_usd": self.usd if self.usage_known else None,
                "elapsed_ms": round(((self.finished or time.monotonic()) - self.started) * 1000),
            },
        }

    def context(self):
        return {
            **({"reviewed_strategies": self.strategies} if self.strategies else {}),
            **({"available_skills": self.skills} if self.skills else {}),
            "prompt": self.prompt,
            "initial": self.initial,
            "editing": self.editing,
            "observation": self.observation,
            "targets": self.targets,
            "history": self.history,
            "issues": deviations(self.targets, self.observation),
            "detailed": self.detailed,
            "last_commands": self.last_commands,
            "last_error": self.last_error,
            "previous_plan": self.work_plan,
            "quality_residuals": quality.assess(self.targets, self.observation, self.triangle_budget),
            "triangle_budget": self.triangle_budget,
            "confirmed_reference_iou": self.fit,
            "request_evidence": self.request_evidence,
            "quality_requested": self.quality_requested,
            **({"visual_review": self.review} if self.review else {}),
        }


async def advance(job, provider, cfg, images=None):
    try:
        async with asyncio.timeout(min(45, max(0, MAX_SECONDS - (time.monotonic() - job.started)))):
            if images:
                require(job.calls < MAX_ROUNDS, "Visual review exceeds round limit", "iteration_budget")
                job.calls += 1
                job.review = await vision.critique(job, provider, cfg, images, MAX_ESTIMATED_USD)
                del images
            while job.calls < MAX_ROUNDS:
                job.calls += 1
                state = job.context()
                followup = bool(job.targets or job.editing or job.history)
                remaining = MAX_ESTIMATED_USD - job.usd
                if followup:
                    remaining = min(remaining, MAX_FOLLOWUP_USD - job.followup_usd)
                # Cancellation or a network error during a paid call can leave charges unknown.
                if cfg.provider != "demo":
                    job.usage_known = False
                try:
                    reply = await decide(provider, cfg, state, remaining)
                except PlanError:
                    # Local admission checks reject the call before the adapter sends it.
                    job.usage_known = True
                    raise
                if reply.model_version:
                    job.reported_models.add(reply.model_version)
                if reply.input_tokens is None or reply.output_tokens is None:
                    job.usage_known = False
                    raise PlanError("usage_missing", "Provider usage required for budget enforcement")
                job.usage_known = True
                job.input_tokens += reply.input_tokens
                job.output_tokens += reply.output_tokens
                spent = (
                    reply.input_tokens * (cfg.input_rate or 0) + reply.output_tokens * (cfg.output_rate or 0)
                ) / 1_000_000
                job.usd += spent
                if followup:
                    job.followup_usd += spent
                require(job.followup_usd <= MAX_FOLLOWUP_USD, "Follow-up cost limit reached", "cost_budget")
                require(job.usd <= MAX_ESTIMATED_USD, "Task cost limit reached", "cost_budget")
                try:
                    raw = reply.plan.encode()
                    require(
                        reply.finish == "stop" and len(raw) <= MAX_MESSAGE, "Invalid or incomplete decision"
                    )
                    action = decode_json(raw)
                    applied = []
                    if job.skills and type(action) is dict and "commands" in action:
                        action["commands"], applied = compose(action["commands"], job.skills)
                    validate_decision(action, job.observation)
                    check_scope(action["steps"], job.targets or action["targets"])
                    for cmd in action["commands"]:
                        if cmd["tool"] == "mesh.fit_mirror":
                            require(
                                any(
                                    t["id"] == cmd["args"]["object"]
                                    and t["mirror_of"] == cmd["args"]["source"]
                                    for t in (job.targets or action["targets"])
                                ),
                                "Undeclared mirror source",
                            )
                    stage = action["stage"]
                    if not job.targets:
                        require(action["targets"], "Declare measurable part targets first")
                        if not job.editing:
                            require(stage == "blockout", "Start with blockout")
                            require(
                                any(s["stage"] == "detail" for s in action["steps"][1:]),
                                "Plan detailing after blockout",
                            )
                    else:
                        require(not action["targets"], "Preserve the accepted targets")
                    if not job.editing and stage in ("detail", "finish"):
                        require(
                            any(h.get("stage") == "blockout" and h.get("applied") for h in job.history),
                            "Inspect a successful blockout first",
                        )
                    if stage == "finish":
                        require(
                            not job.review_requested or job.review is not None,
                            "Inspect diagnostic images first",
                        )
                        require(
                            job.detailed
                            and not state["issues"]
                            and not state["quality_residuals"]
                            and job.last_error is None,
                            "Inspect a successful detail or repair and meet every target before finishing",
                        )
                        if job.fit is not None and job.fit < quality.MIN_FRONT_IOU:
                            if cfg.provider == "demo":
                                job.stop("failed", "needs_review")
                                return
                            raise PlanError(
                                "reference_mismatch", "Confirmed front reference overlap is below 78%"
                            )
                        if job.quality_requested:
                            if cfg.provider == "demo":
                                job.request_check = "brief_verified"
                                job.request_evidence = (
                                    "Observed parts meet the declared shapes and dimensional constraints."
                                )
                            else:
                                if job.checked_revision == job.revision:
                                    job.stop("failed", "needs_review")
                                    return
                                await check_request(job, provider, cfg, MAX_ESTIMATED_USD, MAX_FOLLOWUP_USD)
                                job.checked_revision = job.revision
                                if job.request_check == "repairable":
                                    continue
                                if job.request_check != "supported":
                                    job.stop("failed", "needs_review")
                                    return
                        job.stop("completed")
                        return
                    require(
                        job.last_error is None or action["commands"] != job.last_commands,
                        "Change the batch that failed at the last checkpoint",
                    )
                    if not job.targets:
                        job.targets = action["targets"]
                    correcting = (
                        quality.assess(job.targets, job.observation, job.triangle_budget)
                        or job.request_check == "repairable"
                        or (job.fit is not None and job.fit < quality.MIN_FRONT_IOU)
                    )
                    if stage == "repair" or ((job.editing or job.revision) and correcting):
                        if job.repairs >= quality.MAX_REPAIRS:
                            job.stop("failed", "repair_budget")
                            return
                        job.repairs += 1
                    job.revision += 1
                    job.skill_applications.extend(dict(item, revision=job.revision) for item in applied)
                    job.work_plan = action["steps"]
                    job.state, job.decision = "awaiting_blender", action
                    return
                except (PlanError, UnicodeError) as exc:
                    if getattr(exc, "code", None) in (
                        "cost_budget",
                        "iteration_budget",
                        "usage_missing",
                        "invalid_request_review",
                    ):
                        raise
                    job.history.append({"rejected": str(exc)[:160]})
            job.stop("failed", "iteration_budget")
    except asyncio.CancelledError:
        if job.finished is None:
            job.stop("cancelled")
    except TimeoutError:
        job.usage_known = False
        job.stop("failed", "task_timeout")
    except PlanError as exc:
        if exc.code == "needs_review":
            job.request_check, job.request_evidence = "uncertain", str(exc)[:200]
        job.stop("failed", exc.code)
    except ProviderError as exc:
        job.usage_known = False
        job.stop("failed", str(exc))
    except (ValueError, KeyError):
        job.stop("failed", "invalid_brief")
    except Exception:
        job.stop("failed", "planning_failed")


async def body(request, limit=MAX_MESSAGE):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "expected_json")
    data = bytearray()
    try:
        async with asyncio.timeout(5):
            async for chunk in request.stream():
                if len(data) + len(chunk) > limit:
                    raise HTTPException(413, "request_too_large")
                data.extend(chunk)
        return decode_json(data)
    except TimeoutError:
        raise HTTPException(408, "request_timeout") from None
    except ValueError:
        raise HTTPException(422, "invalid_json") from None


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).digest()


def install(app, cfg, tasks, admit, store=None, accounts=None):
    library = memory_api.Library(store)
    library.install(app, tasks, body)

    async def deliver(job, owner, key):
        if job.capture and job.finished is not None and not job.archived:
            await library.archive(owner, key, job, cfg)
        snapshot = job.snapshot(key, cfg)
        if accounts and job.finished is not None:
            await accounts.record(owner, "agent", snapshot)
        return snapshot

    def lookup(key):
        if key not in tasks:
            raise HTTPException(404, "unknown_job")
        job = tasks[key]
        if job.finished is None and time.monotonic() - job.started >= MAX_SECONDS:
            if job.task and not job.task.done():
                job.task.cancel()
            job.stop("failed", "task_timeout")
        return job

    def schedule(job, owner, key, images=None):
        async def plan():
            if job.category and job.calls == 0:
                async with library.lock:
                    try:
                        if job.capture and await library.call("has_task", owner, key):
                            job.capture = False
                            job.stop("failed", "archived_task")
                            return
                        shapes = sorted(set(re.findall(r"\b(cube|cylinder)s?\b", job.prompt.lower())))
                        hits = (
                            await library.call(
                                "recall", owner, job.category, cfg, job.editing, job.triangle_budget, shapes
                            )
                            if job.recall
                            else []
                        )
                        if job.recall:
                            catalog = await library.call("skill_catalog", owner, job.category, cfg, job.editing, job.triangle_budget)
                            job.skills = {ref: pair[0] for ref, pair in catalog.items()}
                            job.skill_sources = {source for _, sources in catalog.values() for source in sources}
                    except HTTPException:
                        job.stop("failed", "memory_unavailable")
                        return
                    job.sources = [hit["source"] for hit in hits]
                    job.strategies = [hit["strategy"] for hit in hits]
            await advance(job, job.provider, cfg, images)
            if job.capture and job.finished is not None:
                try:
                    await library.archive(owner, key, job, cfg)
                except HTTPException:
                    # The next authenticated poll retries publication and reports database errors.
                    pass

        job.state = "planning"
        async def metered_plan():
            try:
                await plan()
            finally:
                await accounts.record(owner, "agent", job.snapshot(key, cfg))

        job.task = asyncio.create_task(metered_plan() if accounts else plan())

    @app.post("/v2/tasks", status_code=202)
    async def start(request: Request):
        data = await body(request)
        try:
            review = data.get("review_requested", False) if type(data) is dict else False
            require(type(review) is bool, "Invalid review consent")
            extra = set()
            memory = {}
            if type(data) is dict and "memory" in data:
                extra.add("memory")
                memory = memory_api.consent(data["memory"])
                require(data.get("quality") is True, "Memory requires quality measurements")
                if not store:
                    raise HTTPException(503, "memory_unavailable")
            if type(data) is dict and "triangle_budget" in data:
                extra.add("triangle_budget")
                integer(4, 24000)(data["triangle_budget"])
                require(data.get("quality") is True, "Game budget requires quality measurements")
            if type(data) is dict and "quality" in data:
                extra.add("quality")
                require(type(data["quality"]) is bool, "Invalid quality negotiation")
            if type(data) is dict and "review_requested" in data:
                extra.add("review_requested")
                if review and "review_stage" in data:
                    extra.add("review_stage")
            fields(data, {"job_id", "mode", "prompt", "editing", "observation"} | extra)
            stage = data.get("review_stage", "first")
            require(stage in ("first", "detail"), "Invalid review stage")
            key = data["job_id"]
            require(type(key) is str and re.fullmatch(r"[a-f0-9]{32}", key), "Invalid ID")
            require(type(data["prompt"]) is str and 0 < len(data["prompt"].strip()) <= 512, "Invalid prompt")
            observations(data["observation"])
            if data.get("quality"):
                require(all("health" in row for row in data["observation"]), "Missing technical inspection")
            require(
                type(data["editing"]) is bool and data["editing"] == bool(data["observation"]),
                "Invalid scope",
            )
        except ValueError:
            raise HTTPException(422, "invalid_task") from None
        if data["mode"] != ("brief" if cfg.provider == "demo" else "agent"):
            raise HTTPException(409, "provider_mode_mismatch")
        fingerprint = digest(data)
        owner = request.state.owner
        task_key = (owner, key)
        async with app.state.admission_lock:
            if task_key in tasks:
                job = lookup(task_key)
                if job.digest != fingerprint:
                    raise HTTPException(409, "job_conflict")
            else:
                planner = await admit(owner, "agent", key)
                job = tasks[task_key] = AgentTask(
                    fingerprint,
                    data["prompt"],
                    data["observation"],
                    data["editing"],
                    data["observation"],
                    provider=planner,
                    category=memory.get("category", ""),
                    capture=memory.get("capture", False),
                    recall=memory.get("recall", False),
                    review_requested=review,
                    review_stage=stage,
                    quality_requested=data.get("quality", False),
                    triangle_budget=data.get("triangle_budget"),
                )
                schedule(job, owner, key)
        return await deliver(job, owner, key)

    @app.post("/v2/tasks/{key}/feedback", status_code=202)
    async def feedback(key: str, request: Request):
        owner = request.state.owner
        job = lookup((owner, key))
        data = await body(request, vision.LIMIT if job.review_requested else MAX_MESSAGE)
        job = lookup((owner, key))
        try:
            visual = type(data) is dict and "images" in data
            has_fit = type(data) is dict and "reference_iou" in data
            fields(
                data,
                (
                    "job_id",
                    "revision",
                    "observation",
                    "error",
                    *(("images",) if visual else ()),
                    *(("reference_iou",) if has_fit else ()),
                ),
            )
            if has_fit:
                require(
                    job.quality_requested
                    and job.review_requested
                    and type(data["reference_iou"]) in (float, int)
                    and 0 <= data["reference_iou"] <= 1,
                    "Invalid confirmed visual measurement",
                )
            require(not visual or job.review_requested, "Image sharing was not requested")
            require(data["job_id"] == key, "Unexpected task")
            integer(1, MAX_ROUNDS)(data["revision"])
            observations(data["observation"])
            if job.quality_requested:
                require(all("health" in row for row in data["observation"]), "Missing technical inspection")
            error = data["error"]
            require(error is None or type(error) is str and 0 < len(error) <= 200, "Invalid step error")
        except ValueError:
            raise HTTPException(422, "invalid_feedback") from None
        fingerprint = digest(data)
        if fingerprint == job.last_ack:
            return await deliver(job, owner, key)
        if job.state != "awaiting_blender" or job.revision != data["revision"]:
            raise HTTPException(409, "stale_checkpoint")
        action = job.decision
        expected = (
            job.review_requested
            and job.review is None
            and error is None
            and (job.review_stage == "first" or action["stage"] == "detail")
        )
        if expected != visual:
            raise HTTPException(422, "unexpected_visual_evidence")
        try:
            images = vision.frames(data["images"]) if visual else None
        except ValueError:
            raise HTTPException(422, "invalid_image") from None
        ids = {r["id"] for r in job.observation}
        if error is None:
            ids.update(c["args"]["id"] for c in action["commands"] if "id" in c["args"])
        if ids != {r["id"] for r in data["observation"]}:
            raise HTTPException(409, "checkpoint_parts_changed")
        if job.quality_requested:
            if error and data["observation"] != job.observation:
                raise HTTPException(409, "checkpoint_not_restored")
            if job.fit is not None and (not has_fit or (error and data["reference_iou"] != job.fit)):
                raise HTTPException(409, "visual_checkpoint_changed")
            if not error:
                baseline = quality.assess(job.targets, job.observation, job.triangle_budget)
                candidate = quality.assess(job.targets, data["observation"], job.triangle_budget)
                # The first local reference measurement has no server-side baseline yet.
                stage = action["stage"]
                if stage == "repair" and has_fit and job.fit is None:
                    stage = "detail"
                regression = quality.compare(
                    baseline,
                    candidate,
                    {r["id"] for r in job.observation},
                    stage,
                    {"front_iou": job.fit} if job.fit is not None else {},
                    {"front_iou": data["reference_iou"]} if has_fit else {},
                )
                if regression:
                    raise HTTPException(409, "checkpoint_quality_rejected")
        if job.capture:
            job.trace.append(checkpoint(job, action, data["observation"], error))
        job.last_ack = fingerprint
        job.fit = data.get("reference_iou", job.fit)
        job.last_commands, job.last_error = action["commands"], error
        job.observation = data["observation"]
        job.history.append(
            {
                "stage": action["stage"],
                "reason": action["reason"],
                "applied": error is None,
                "tools": [c["tool"] for c in action["commands"]],
                "error": error,
                "issues": deviations(job.targets, job.observation),
            }
        )
        job.detailed |= action["stage"] == "detail" and error is None
        job.decision = None
        executions = [h for h in job.history if "applied" in h]
        if error and len(executions) >= 2 and executions[-2]["applied"] is False:
            job.stop("failed", "no_progress")
            return await deliver(job, owner, key)
        schedule(job, owner, key, images)
        return await deliver(job, owner, key)

    @app.get("/v2/tasks/{key}")
    async def status(key: str, request: Request):
        owner = request.state.owner
        return await deliver(lookup((owner, key)), owner, key)

    @app.delete("/v2/tasks/{key}")
    async def cancel(key: str, request: Request):
        owner = request.state.owner
        job = lookup((owner, key))
        if job.finished is None:
            job.stop("cancelled")
            job.task.cancel()
        return await deliver(job, owner, key)
