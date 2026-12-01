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
from .providers import ProviderError
from .task_planner import decide
from . import vision

MAX_ESTIMATED_USD = 0.20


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

    def stop(self, state, error=None):
        self.state, self.finished, self.error = state, time.monotonic(), error
        self.decision = None

    def snapshot(self, key, cfg):
        return {
            "version": 2,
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
                reply = await decide(provider, cfg, state, MAX_ESTIMATED_USD - job.usd)
                if reply.input_tokens is None or reply.output_tokens is None:
                    job.usage_known = False
                    raise PlanError("usage_missing", "Provider usage required for budget enforcement")
                job.input_tokens += reply.input_tokens
                job.output_tokens += reply.output_tokens
                job.usd += (
                    reply.input_tokens * (cfg.input_rate or 0) + reply.output_tokens * (cfg.output_rate or 0)
                ) / 1_000_000
                require(job.usd <= MAX_ESTIMATED_USD, "Task cost limit reached", "cost_budget")
                try:
                    raw = reply.plan.encode()
                    require(
                        reply.finish == "stop" and len(raw) <= MAX_MESSAGE, "Invalid or incomplete decision"
                    )
                    action = decode_json(raw)
                    validate_decision(action, job.observation)
                    check_scope(action["steps"], job.targets or action["targets"])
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
                        require(not job.review_requested or job.review is not None, "Inspect diagnostic images first")
                        require(
                            job.detailed and not state["issues"] and job.last_error is None,
                            "Inspect a successful detail or repair and meet every target before finishing",
                        )
                        job.stop("completed")
                        return
                    require(
                        job.last_error is None or action["commands"] != job.last_commands,
                        "Change the batch that failed at the last checkpoint",
                    )
                    if not job.targets:
                        job.targets = action["targets"]
                    job.revision += 1
                    job.work_plan = action["steps"]
                    job.state, job.decision = "awaiting_blender", action
                    return
                except (PlanError, UnicodeError) as exc:
                    job.history.append({"rejected": str(exc)[:160]})
            job.stop("failed", "iteration_budget")
    except asyncio.CancelledError:
        if job.finished is None:
            job.stop("cancelled")
    except TimeoutError:
        job.usage_known = False
        job.stop("failed", "task_timeout")
    except PlanError as exc:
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


def install(app, cfg, tasks, admit):
    def lookup(key):
        if key not in tasks:
            raise HTTPException(404, "unknown_job")
        job = tasks[key]
        if job.finished is None and time.monotonic() - job.started >= MAX_SECONDS:
            if job.task and not job.task.done():
                job.task.cancel()
            job.stop("failed", "task_timeout")
        return job

    def schedule(job, images=None):
        job.state = "planning"
        job.task = asyncio.create_task(advance(job, app.state.provider, cfg, images))

    @app.post("/v2/tasks", status_code=202)
    async def start(request: Request):
        data = await body(request)
        try:
            review = data.get("review_requested", False) if type(data) is dict else False
            require(type(review) is bool, "Invalid review consent")
            extra = set()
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
            require(
                type(data["editing"]) is bool and data["editing"] == bool(data["observation"]),
                "Invalid scope",
            )
        except ValueError:
            raise HTTPException(422, "invalid_task") from None
        if data["mode"] != ("brief" if cfg.provider == "demo" else "agent"):
            raise HTTPException(409, "provider_mode_mismatch")
        fingerprint = digest(data)
        if key in tasks:
            job = lookup(key)
            if job.digest != fingerprint:
                raise HTTPException(409, "job_conflict")
        else:
            admit()
            job = tasks[key] = AgentTask(
                fingerprint, data["prompt"], data["observation"], data["editing"], data["observation"],
                review_requested=review, review_stage=stage
            )
            schedule(job)
        return job.snapshot(key, cfg)

    @app.post("/v2/tasks/{key}/feedback", status_code=202)
    async def feedback(key: str, request: Request):
        job = lookup(key)
        data = await body(request, vision.LIMIT if job.review_requested else MAX_MESSAGE)
        try:
            visual = type(data) is dict and "images" in data
            fields(data, ("job_id", "revision", "observation", "error", *(("images",) if visual else ())))
            require(not visual or job.review_requested, "Image sharing was not requested")
            require(data["job_id"] == key, "Unexpected task")
            integer(1, MAX_ROUNDS)(data["revision"])
            observations(data["observation"])
            error = data["error"]
            require(error is None or type(error) is str and 0 < len(error) <= 200, "Invalid step error")
        except ValueError:
            raise HTTPException(422, "invalid_feedback") from None
        fingerprint = digest(data)
        if fingerprint == job.last_ack:
            return job.snapshot(key, cfg)
        if job.state != "awaiting_blender" or job.revision != data["revision"]:
            raise HTTPException(409, "stale_checkpoint")
        action = job.decision
        expected = (job.review_requested and job.review is None and error is None and
                    (job.review_stage == "first" or action["stage"] == "detail"))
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
        job.last_ack = fingerprint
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
        schedule(job, images)
        return job.snapshot(key, cfg)

    @app.get("/v2/tasks/{key}")
    async def status(key: str):
        return lookup(key).snapshot(key, cfg)

    @app.delete("/v2/tasks/{key}")
    async def cancel(key: str):
        job = lookup(key)
        if job.finished is None:
            job.stop("cancelled")
            job.task.cancel()
        return job.snapshot(key, cfg)
