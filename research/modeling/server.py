"""One disposable loopback benchmark server. Record model usage without retaining keys or image payloads."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import time

import httpx
import uvicorn

from backend import agent, request_review, vision
from backend.api import create_app
from backend.providers import ChatProvider
from backend.settings import Settings


class Recorder(ChatProvider):
    def __init__(self, cfg, client, path):
        super().__init__(cfg, client)
        self.path = path

    def event(self, **row):
        with self.path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(row, allow_nan=False) + "\n")

    async def complete(self, instructions, content):
        kind = (
            "vision"
            if instructions == vision.GUIDE
            else "request_review"
            if instructions == request_review.GUIDE
            else "plan"
        )
        self.event(event="call", kind=kind)
        started = time.monotonic()
        try:
            reply = await super().complete(instructions, content)
        except BaseException as exc:
            self.event(event="interrupted", kind=kind, error=type(exc).__name__)
            raise
        self.event(
            event="reply",
            kind=kind,
            model=reply.model_version,
            finish=reply.finish,
            input_tokens=reply.input_tokens,
            output_tokens=reply.output_tokens,
            seconds=time.monotonic() - started,
        )
        return reply


async def serve(port):
    cfg = Settings.from_env()
    if cfg.provider not in ("openai", "compatible"):
        raise ValueError("The professional benchmark requires a live model endpoint")
    cap = float(os.environ["AGAMA_BENCH_CAP"])
    if not 0 <= cap <= agent.MAX_ESTIMATED_USD:
        raise ValueError("Invalid per-run cap")
    agent.MAX_ESTIMATED_USD = cap
    agent.MAX_FOLLOWUP_USD = min(cap, agent.MAX_FOLLOWUP_USD)
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(35, connect=5), trust_env=False, follow_redirects=False
    ) as client:
        adapter = Recorder(cfg, client, Path(os.environ["AGAMA_BENCH_TRACE"]))

        async def count_request(_request):
            adapter.event(event="http_attempt")

        client.event_hooks["request"].append(count_request)
        advance = agent.advance

        async def traced_advance(job, provider, settings, images=None):
            start = len(job.history)
            try:
                return await advance(job, provider, settings, images)
            finally:
                for entry in job.history[start:]:
                    if "rejected" in entry:
                        adapter.event(
                            event="validation_error", reason=entry["rejected"]
                        )

        agent.advance = traced_advance
        app = create_app(cfg, adapter)
        await uvicorn.Server(
            uvicorn.Config(
                app,
                host="127.0.0.1",
                port=port,
                proxy_headers=False,
                access_log=False,
                limit_concurrency=24,
            )
        ).serve()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    asyncio.run(serve(parser.parse_args().port))
