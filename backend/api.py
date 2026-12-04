"""Single-process loopback development API. All job-state changes run on one event loop."""

import asyncio
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
import hashlib
import logging
from django.db import DatabaseError
import time
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
import httpx
from pydantic import BaseModel, ConfigDict, Field

from contracts.v1.contract import PlanError, decode_json, parse_plan
from .providers import AIProvider, ChatProvider, DemoProvider, ProviderError
from .settings import Settings
from .experience import Store
from . import agent

Count = Annotated[int, Field(ge=0, le=1_000_000)]
Size = Annotated[float, Field(ge=0, le=1e8, allow_inf_nan=False)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class MeshSummary(Input):
    vertices: Count
    edges: Count
    polygons: Count
    triangles: Count
    dimensions: Annotated[list[Size], Field(min_length=3, max_length=3)]


class ModelingRequest(Input):
    job_id: Annotated[str, Field(pattern=r"^[a-f0-9]{32}$", min_length=32, max_length=32)]
    mode: Literal["live", "demo"]
    prompt: Annotated[str, Field(min_length=1, max_length=512)]
    inspection: Annotated[list[MeshSummary], Field(max_length=1)]


@dataclass
class Job:
    digest: bytes
    persisted: bool = False
    state: str = "planning"
    started: float = field(default_factory=time.monotonic)
    finished: float | None = None
    plan: str | None = None
    error: str | None = None
    task: asyncio.Task | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_usd: float | None = None

    def snapshot(self, job_id, cfg):
        return {"version": 1, "job_id": job_id, "status": self.state, "provider": cfg.provider,
                "model": cfg.model, "plan": self.plan, "error": self.error, "usage": {
                    "input_tokens": self.input_tokens, "output_tokens": self.output_tokens,
                    "elapsed_ms": round(((self.finished or time.monotonic()) - self.started) * 1000),
                    "estimated_usd": self.estimated_usd}}


def create_app(settings: Settings | None = None, provider: AIProvider | None = None, *, accounts=None) -> FastAPI:
    cfg = settings or Settings.from_env()
    jobs = {}
    agents = {}
    admission_lock = asyncio.Lock()
    starts = deque()
    requests = deque()

    @asynccontextmanager
    async def lifespan(app):
        if accounts:
            await accounts.recover()
        async with httpx.AsyncClient(timeout=httpx.Timeout(35, connect=5), trust_env=False,
                                     follow_redirects=False) as client:
            app.state.provider = provider or (DemoProvider() if cfg.provider == "demo" else ChatProvider(cfg, client))
            sweeper = asyncio.create_task(check_deadlines()) if accounts else None
            try:
                yield
            finally:
                tasks = [job.task for pool in (jobs, agents) for job in pool.values()
                         if job.task and not job.task.done()]
                if sweeper:
                    tasks.append(sweeper)
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)

    app = FastAPI(title="Agama AI development API", lifespan=lifespan, docs_url=None,
                  redoc_url=None, openapi_url=None)

    def forget(owner):
        for pool in (jobs, agents):
            for key in [key for key in pool if key[0] == owner]:
                job = pool.pop(key)
                if job.task:
                    job.task.cancel()

    app.state.forget = forget

    def expire(queue, now):
        while queue and queue[0] <= now - 60:
            queue.popleft()

    @app.middleware("http")
    async def local_access(request: Request, call_next):
        host = request.headers.get("host", "").split(":")[0]
        if (not request.client or request.client.host != "127.0.0.1" or host != "127.0.0.1"
                or "origin" in request.headers or "forwarded" in request.headers
                or any(k.startswith("x-forwarded-") for k in request.headers)):
            return JSONResponse({"detail": "loopback_only"}, 403)
        now = time.monotonic()
        expire(requests, now)
        if len(requests) >= 300:
            return JSONResponse({"detail": "request_limit"}, 429)
        requests.append(now)
        auth = request.headers.get("authorization", "")
        request.state.owner = await accounts.principal(auth) if accounts else cfg.principal(auth)
        if request.state.owner is None:
            return JSONResponse({"detail": "account_login_required" if accounts else "pairing_required"}, 401)
        return await call_next(request)

    async def persist(job, owner, mode, key):
        terminal = job.finished is not None
        if job.persisted:
            return
        try:
            await accounts.record(owner, mode, job.snapshot(key, cfg))
        except DatabaseError:
            logging.getLogger(__name__).warning("Job accounting unavailable; terminal writes will retry")
        else:
            if terminal:
                job.persisted = True

    async def generate(job, spec, owner, planner):
        try:
            async with asyncio.timeout(45):
                reply = await planner.plan(spec.prompt, [x.model_dump() for x in spec.inspection])
                job.input_tokens, job.output_tokens = reply.input_tokens, reply.output_tokens
                if cfg.provider == "demo":
                    job.estimated_usd = 0.0
                elif None not in (reply.input_tokens, reply.output_tokens, cfg.input_rate, cfg.output_rate):
                    job.estimated_usd = (reply.input_tokens * cfg.input_rate +
                                         reply.output_tokens * cfg.output_rate) / 1_000_000
                if reply.finish != "stop":
                    raise ProviderError("model_incomplete")
                commands = parse_plan(reply.plan.encode())
                if not any(c["tool"] in ("mesh.create", "primitive.create") for c in commands):
                    raise ProviderError("model_created_no_mesh")
                job.plan = reply.plan
                job.state = "completed"
        except asyncio.CancelledError:
            job.state = "cancelled"
        except (PlanError, UnicodeError):
            job.state, job.error = "failed", "invalid_model_plan"
        except TimeoutError:
            job.state, job.error = "failed", "provider_timeout"
        except ProviderError as exc:
            job.state, job.error = "failed", str(exc)
        except Exception:
            job.state, job.error = "failed", "planning_failed"
        finally:
            job.finished = time.monotonic()
            if accounts:
                await persist(job, owner, "planner", spec.job_id)

    async def check_deadlines():
        next_billing = 0
        while True:
            if time.monotonic() >= next_billing:
                await accounts.billing_tick()
                next_billing = time.monotonic() + 60
            await asyncio.sleep(2)
            for (owner, key), job in list(agents.items()):
                if job.state == "awaiting_blender" and time.monotonic() - job.started >= agent.MAX_SECONDS:
                    job.stop("failed", "task_timeout")
            for mode, pool in (("agent", agents), ("planner", jobs)):
                for (owner, key), job in list(pool.items()):
                    if job.finished is not None and not job.persisted:
                        await persist(job, owner, mode, key)

    def prune():
        now = time.monotonic()
        for task in agents.values():
            if not accounts and task.state == "awaiting_blender" and now - task.started >= agent.MAX_SECONDS:
                task.stop("failed", "task_timeout")
        for pool in (jobs, agents):
            for key in [k for k, j in pool.items() if (not accounts or j.persisted) and j.finished is not None and j.finished <= now - 300]:
                del pool[key]

    async def admit(owner, mode, key):
        prune()
        now = time.monotonic()
        expire(starts, now)
        active = sum(j.finished is None for pool in (jobs, agents) for j in pool.values())
        if len(starts) >= 6 or active >= 2 or len(jobs) + len(agents) >= 64:
            raise HTTPException(429, "job_limit")
        planner = app.state.provider
        if accounts:
            planner = await accounts.begin(owner, mode, key, cfg, planner)
        starts.append(now)
        return planner

    @app.post("/v1/jobs", status_code=202)
    async def submit(request: Request):
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "expected_json")
        data = bytearray()
        try:
            async with asyncio.timeout(5):
                async for part in request.stream():
                    if len(data) + len(part) > 8192:
                        raise HTTPException(413, "request_too_large")
                    data.extend(part)
        except TimeoutError:
            raise HTTPException(408, "request_timeout") from None
        try:
            spec = ModelingRequest.model_validate(decode_json(data))
            if not spec.prompt.strip():
                raise ValueError()
        except ValueError:
            raise HTTPException(422, "invalid_request") from None
        if (cfg.provider == "demo") != (spec.mode == "demo"):
            raise HTTPException(409, "provider_mode_mismatch")
        prune()
        digest = hashlib.sha256(spec.model_dump_json().encode()).digest()
        key = (request.state.owner, spec.job_id)
        async with admission_lock:
            if key in jobs:
                if jobs[key].digest != digest:
                    raise HTTPException(409, "job_conflict")
                return jobs[key].snapshot(spec.job_id, cfg)
            planner = await admit(key[0], "planner", spec.job_id)
            job = jobs[key] = Job(digest)
            job.task = asyncio.create_task(generate(job, spec, key[0], planner))
        return job.snapshot(spec.job_id, cfg)

    def lookup(key):
        prune()
        if key not in jobs:
            raise HTTPException(404, "unknown_job")
        return jobs[key]

    @app.get("/v1/jobs/{key}")
    async def status(key: str, request: Request):
        return lookup((request.state.owner, key)).snapshot(key, cfg)

    @app.delete("/v1/jobs/{key}")
    async def cancel(key: str, request: Request):
        job = lookup((request.state.owner, key))
        if job.state == "planning":
            job.state, job.finished = "cancelled", time.monotonic()
            job.task.cancel()
            if accounts:
                await persist(job, request.state.owner, "planner", key)
        return job.snapshot(key, cfg)

    app.state.admission_lock = admission_lock
    agent.install(app, cfg, agents, admit, Store(cfg.database_url) if cfg.database_url else None, persist if accounts else None)
    return app
