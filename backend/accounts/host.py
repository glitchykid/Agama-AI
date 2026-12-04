"""Compose the private web account, public static export and authenticated modeling API."""

import asyncio
from collections import deque
import os
import logging
from functools import partial
from pathlib import Path
from time import monotonic

from django.core.asgi import get_asgi_application
from starlette.responses import PlainTextResponse
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles

_disconnect = None


def forget(owner):
    if _disconnect:
        _disconnect(owner)


def create(port):
    os.environ["DJANGO_SETTINGS_MODULE"] = "backend.accounts.settings"
    os.environ["AGAMA_ACCOUNT_PORT"] = str(port)
    django_app = get_asgi_application()
    from backend.api import create_app
    from backend.settings import Settings
    from django.conf import settings
    from .models import BetaCohort
    from . import bridge

    if not settings.PRIVATE_BETA and BetaCohort.objects.filter(capacity__gt=0).exists():
        raise RuntimeError("This cohort requires private beta mode. Start with --beta.")

    api = create_app(Settings.from_env(accounts=True), accounts=bridge)
    export = Path(__file__).resolve().parents[2] / "web" / "out"
    site = StaticFiles(directory=export, html=True) if export.is_dir() else None
    posts = deque()
    address = f"127.0.0.1:{port}".encode()

    async def app(scope, receive, send):
        global _disconnect
        if scope["type"] == "lifespan":
            loop = asyncio.get_running_loop()
            _disconnect = partial(loop.call_soon_threadsafe, api.state.forget)
            try:
                return await api(scope, receive, send)
            finally:
                _disconnect = None
        headers = dict(scope["headers"])
        if (
            scope.get("client", (None,))[0] != "127.0.0.1"
            or headers.get(b"host") != address
            or any(k == b"forwarded" or k.startswith(b"x-forwarded-") for k in headers)
        ):
            return await PlainTextResponse("Loopback host required", 403)(
                scope, receive, send
            )
        path = scope["path"]
        if path.startswith("/account/"):
            method = scope["method"]
            if method not in {"GET", "HEAD", "POST"}:
                return await PlainTextResponse("Method not allowed", 405)(
                    scope, receive, send
                )
            if method != "POST" and (
                b"transfer-encoding" in headers
                or headers.get(b"content-length", b"0") != b"0"
            ):
                return await PlainTextResponse("Unexpected request body", 400)(
                    scope, receive, send
                )
            if method == "POST":
                now = monotonic()
                while posts and posts[0] <= now - 60:
                    posts.popleft()
                if len(posts) >= 90:
                    return await PlainTextResponse("Try again later", 429)(
                        scope, receive, send
                    )
                posts.append(now)
                if headers.get(b"origin", b"http://" + address) != b"http://" + address:
                    return await PlainTextResponse("Unexpected origin", 403)(
                        scope, receive, send
                    )
                size = headers.get(b"content-length", b"")
                if (
                    not size.isdigit()
                    or len(size) > 6
                    or int(size) > 16384
                    or b"transfer-encoding" in headers
                ):
                    return await PlainTextResponse("Size limit", 413)(
                        scope, receive, send
                    )

            async def private_send(message):
                if message["type"] == "http.response.start":
                    message["headers"] = [
                        (k, v)
                        for k, v in message["headers"]
                        if k.lower() != b"cache-control"
                    ] + [
                        (b"cache-control", b"no-store"),
                        (b"x-robots-tag", b"noindex"),
                        (
                            b"content-security-policy",
                            b"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
                        ),
                    ]
                await send(message)

            return await django_app(scope, receive, private_send)
        if path.startswith(("/v1/", "/v2/")):
            started = completed = False

            async def track(message):
                nonlocal started, completed
                if message["type"] == "http.response.start":
                    started = True
                elif message["type"] == "http.response.body":
                    completed = not message.get("more_body", False)
                await send(message)

            try:
                return await api(scope, receive, track)
            except Exception:
                # Starlette may re-raise after already sending an opaque 500.
                logging.getLogger(__name__).error("Modeling API request failed")
                if not started:
                    return await PlainTextResponse("Service unavailable", 503)(scope, receive, send)
                if not completed:
                    raise RuntimeError("Modeling response interrupted") from None
                return
        if site:
            try:
                return await site(scope, receive, send)
            except HTTPException as exc:
                return await PlainTextResponse("Page unavailable", exc.status_code)(
                    scope, receive, send
                )
        return await PlainTextResponse("Open /account/", 404)(scope, receive, send)

    return app
