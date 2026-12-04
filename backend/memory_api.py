"""Owner-scoped experience lifecycle on the authenticated loopback API."""

import asyncio
import re

from fastapi import HTTPException, Request
import psycopg

from .experience import CATEGORIES, MemoryLimit, episode


def consent(value):
    if (
        type(value) is not dict
        or set(value) != {"version", "category", "recall", "capture"}
        or type(value["version"]) is not int
        or value["version"] != 1
        or value["category"] not in CATEGORIES
        or any(type(value[k]) is not bool for k in ("recall", "capture"))
        or not (value["recall"] or value["capture"])
    ):
        raise ValueError("Invalid private memory request")
    return value


class Library:
    def __init__(self, store):
        self.store = store
        # This API supports one server worker. Order archive, rating and erasure operations.
        self.lock = asyncio.Lock()

    async def call(self, method, *args):
        if self.store is None:
            raise HTTPException(503, "memory_unavailable")
        try:
            op = asyncio.create_task(asyncio.to_thread(getattr(self.store, method), *args))
            try:
                return await asyncio.shield(op)
            except asyncio.CancelledError:
                await op
                raise
        except KeyError:
            raise HTTPException(404, "unknown_experience") from None
        except MemoryLimit:
            raise HTTPException(409, "memory_full") from None
        except ValueError as exc:
            if str(exc) == "stale_revision":
                raise HTTPException(409, "stale_revision") from None
            raise HTTPException(503, "memory_unavailable") from None
        except psycopg.Error:
            raise HTTPException(503, "memory_unavailable") from None

    async def archive(self, owner, key, job, cfg):
        async with self.lock:
            if job.capture and job.finished is not None and not job.archived:
                await self.call("put", owner, episode(job, cfg, key))
                job.archived = True

    def install(self, app, tasks, body):
        def valid(key):
            if not re.fullmatch(r"[a-f0-9]{32}", key):
                raise HTTPException(404, "unknown_experience")

        @app.get("/v1/experience")
        async def records(request: Request):
            return {
                "version": 1,
                "records": await self.call("records", request.state.owner),
            }

        @app.get("/v1/experience/{key}")
        async def export(key: str, request: Request):
            valid(key)
            return await self.call("records", request.state.owner, key)

        @app.put("/v1/experience/{key}/rating")
        async def rate(key: str, request: Request):
            valid(key)
            data = await body(request, 1024)
            if (
                type(data) is not dict
                or set(data) != {"rating", "revision"}
                or type(data["rating"]) is not int
                or not 1 <= data["rating"] <= 5
                or type(data["revision"]) is not int
                or not 1 <= data["revision"] < 2**31
            ):
                raise HTTPException(422, "invalid_rating")
            async with self.lock:
                revision = await self.call("rate", request.state.owner, key, data["rating"], data["revision"])
                if data["rating"] < 4:
                    invalidate(request.state.owner, key)
                else:
                    await self.call("discover_skills", request.state.owner, key)
            return {"revision": revision}

        @app.put("/v1/experience/{key}/skill-consent")
        async def grant(key: str, request: Request):
            valid(key)
            data = await body(request, 1024)
            if type(data) is not dict or set(data) != {"allowed"} or type(data["allowed"]) is not bool:
                raise HTTPException(422, "invalid_consent")
            owner = request.state.owner
            async with self.lock:
                allowed = await self.call("grant_skills", owner, key, data["allowed"])
                if allowed:
                    await self.call("discover_skills", owner, key)
                else:
                    invalidate(owner, key)
            return {"allowed": allowed}

        def invalidate(owner, key):
            for (user, job_key), job in list(tasks.items()):
                if (
                    user == owner
                    and job.category
                    and (key is None or key == job_key or key in job.sources or key in job.skill_sources)
                ):
                    job.capture = False
                    job.trace.clear()
                    job.strategies.clear()
                    job.skills.clear()
                    if job.task and not job.task.done():
                        job.task.cancel()
                    del tasks[(user, job_key)]

        async def forget(owner, key):
            async with self.lock:
                count = await self.call("erase", owner, key)
                invalidate(owner, key)
                return {"deleted": count}

        @app.delete("/v1/experience/{key}")
        async def erase_one(key: str, request: Request):
            valid(key)
            return await forget(request.state.owner, key)

        @app.delete("/v1/experience")
        async def erase_all(request: Request):
            return await forget(request.state.owner, None)
