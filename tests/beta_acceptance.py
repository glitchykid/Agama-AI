"""Exercise the private beta host and database. Only run via scripts/check_memory.py --beta."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
import secrets
import socket
import sys
import threading
import time
from unittest.mock import patch
from uuid import uuid4

import django
import httpx

from tests.account_acceptance import form, host, ok, pair, register


def restored(write=False):
    from django.db import connection, transaction
    from backend.accounts.models import (
        BetaCohort,
        BetaFeedback,
        BetaInvite,
        BetaSample,
        Run,
    )

    from backend.billing.models import Entry, Receipt, SandboxDelivery, Subscription
    from backend.billing.provider import PLANS
    from backend.billing.subscriptions import deliver, issue

    if write:
        sub = Subscription.objects.create(user=BetaInvite.objects.get(user__isnull=False).user)
        issue(sub.pk, 0, "paid", "sample-a", uuid4())
    # Retry the same signed sandbox event across restore and the application rollback.
    delivery = SandboxDelivery.objects.get()
    deliver(delivery)
    assert Receipt.objects.filter(event_id=delivery.id).count() == 1
    entry = Entry.objects.get()
    assert entry.kind == "grant" and entry.available == PLANS["sample-a"].credits
    assert BetaCohort.objects.get(pk=1).capacity == 2
    assert BetaFeedback.objects.filter(message="One voluntary note.").count() == 1
    assert BetaInvite.objects.filter(user__isnull=False).count() == 1
    assert BetaSample.objects.filter(incident="worker_interrupted").count() == 1
    assert Run.objects.filter(status="interrupted").exists()
    for tenant in ("pilot_a", "pilot_b"):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute("SELECT set_config('agama.owner', %s, true)", [tenant])
            if write:
                cursor.execute(
                    "INSERT INTO agama_strategy VALUES (%s, 'restore', '{}'::jsonb)",
                    [tenant],
                )
            cursor.execute("SELECT owner FROM agama_strategy")
            assert cursor.fetchall() == [(tenant,)]
    print("Private records, admission and row isolation verified.", flush=True)


def exercise(port):
    from django.contrib.auth import get_user_model
    from django.db import OperationalError, connections
    from django.utils import timezone
    from backend.accounts import beta, bridge
    from backend.accounts.models import BetaFeedback, BetaInvite, BetaSample, Run
    from backend.providers import DemoProvider

    password = secrets.token_urlsafe(24)
    email = "pilot@example.invalid"
    base = f"http://127.0.0.1:{port}"
    beta.capacity(1)

    def issue(i):
        try:
            beta.issue(f"slot{i}@example.invalid")
            return 1
        except ValueError:
            return 0
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(issue, range(8))) == 1
    seat = BetaInvite.objects.get()
    seat.expires = timezone.now() - timedelta(seconds=1)
    seat.save()
    pk, code = beta.issue(email)
    assert BetaInvite.objects.get(pk=pk).digest != code
    with (
        httpx.Client(base_url=base, trust_env=False) as client,
        httpx.Client(base_url=base, trust_env=False) as other,
    ):
        for address, token in ((email, "invalid"), ("other@example.invalid", code)):
            response = form(
                client,
                "/account/signup/",
                email=address,
                password1=password,
                password2=password,
                invitation=token,
            )
            assert (
                response.status_code == 200
                and "invitation is unavailable" in response.text
            )
        assert list(get_user_model().objects.values_list("username", flat=True)) == [
            "before-beta"
        ]
        assert Run.objects.filter(
            user__username="before-beta", status="completed", elapsed_ms=123
        ).exists()
        register(client, email, password, invitation=code)
        assert not beta.available(email, code).exists()
        user = get_user_model().objects.get(email=email)
        headers = pair(client, port)
        beta.capacity(2)
        other_email = "second@example.invalid"
        other_pk, other_code = beta.issue(other_email)
        register(other, other_email, password, invitation=other_code)
        other_headers = pair(other, port)
        beta.revoke(other_pk)
        ok(other.get("/account/"), 403)
        ok(other.get("/v1/jobs/1", headers=other_headers), 401)
        replacement, replacement_code = beta.issue(other_email)
        ok(form(other, "/account/beta/join/", invitation=replacement_code), 302)
        ok(other.get("/account/"), 200)
        ok(other.get("/v1/jobs/1", headers=other_headers), 401)
        beta.revoke(replacement)

        async def offline(_header):
            raise OperationalError("private database detail")

        with patch.object(bridge, "principal", offline):
            reply = ok(client.get("/v1/jobs/1", headers=headers), 500, 503)
            assert "private database detail" not in reply.text
        ok(client.get("/account/service/"), 403)
        ok(
            client.post("/account/beta/", data={"action": "consent", "allow": "on"}),
            403,
        )
        ok(
            form(
                client,
                "/account/beta/",
                action="feedback",
                category="quality",
                rating=5,
                message="One voluntary note.",
            ),
            302,
        )
        assert BetaFeedback.objects.get().invite_id == pk

        gate = threading.Event()

        async def failure(self, *args):
            while not gate.is_set():
                await asyncio.sleep(0.025)
            raise RuntimeError("private provider detail")

        def post(i):
            key = uuid4().hex
            start = time.perf_counter()
            response = client.post(
                "/v1/jobs",
                headers=headers,
                json={
                    "job_id": key,
                    "mode": "demo",
                    "prompt": "a private description",
                    "inspection": [],
                },
            )
            return (
                response.status_code,
                key,
                round(1000 * (time.perf_counter() - start), 1),
            )

        ok(
            form(client, "/account/beta/", action="incident", kind="blender_exited"),
            403,
        )
        original = bridge.record
        failed_once = False

        async def transient(*args):
            nonlocal failed_once
            if not failed_once:
                failed_once = True
                raise OperationalError("synthetic transient database failure")
            return await original(*args)

        with (
            patch.object(DemoProvider, "plan", failure),
            patch.object(bridge, "record", transient),
        ):
            with ThreadPoolExecutor(max_workers=12) as pool:
                rows = list(pool.map(post, range(12)))
            accepted = [key for status, key, _ in rows if status == 202]
            assert (
                len(accepted) == 2 and sum(status == 429 for status, _, _ in rows) == 10
            ), rows
            gate.set()
            for _ in range(90):
                if Run.objects.filter(status="failed").count() == 2:
                    break
                time.sleep(0.1)
            assert failed_once and Run.objects.filter(status="failed").count() == 2
            assert not BetaSample.objects.exists()
            ok(form(client, "/account/beta/", action="consent", allow="on"), 302)
            status, key, _ = post(12)
            assert status == 202
            for _ in range(60):
                if BetaSample.objects.filter(incident="planning_failed").exists():
                    break
                time.sleep(0.05)
            sample = BetaSample.objects.values().get()
            assert sample["incident"] == "planning_failed" and "private" not in str(
                sample
            )
            assert (
                "private provider detail"
                not in client.get("/v1/jobs/" + key, headers=headers).text
            )
        ok(form(client, "/account/beta/", action="incident", kind="unrecognized"), 400)
        ok(
            form(client, "/account/beta/", action="incident", kind="blender_exited"),
            302,
        )
        assert (
            BetaSample.objects.filter(incident="blender_exited", run=None).count() == 1
        )
        ok(form(client, "/account/beta/", action="consent"), 302)
        assert not BetaSample.objects.exists()
        ok(form(client, "/account/beta/", action="consent", allow="on"), 302)
        Run.objects.create(
            user=user, key=uuid4().hex, mode="agent", status="awaiting_blender"
        )
        asyncio.run(bridge.recover())
        print(
            f"LOAD 12 simultaneous submissions: 2 admitted, 10 limited; max response {max(r[2] for r in rows)} ms",
            flush=True,
        )
        from django.core.management import call_command
        from io import StringIO
        import json

        out = StringIO()
        call_command("beta_report", stdout=out)
        report = json.loads(out.getvalue())
        assert report["capacity"] == 2 and "One voluntary note." not in out.getvalue()
        assert any(
            row["incident"] == "worker_interrupted" for row in report["diagnostics"]
        )
        restored(write=True)


if __name__ == "__main__":
    assert (
        os.environ["AGAMA_TEST_PRIVATE_DB"] == os.environ["AGAMA_PRIVATE_BETA"] == "1"
    )
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "backend.accounts.settings")
    if "--before-migration" in sys.argv:
        django.setup()
        from django.contrib.auth import get_user_model
        from backend.accounts.models import Run

        legacy = get_user_model().objects.create_user(username="before-beta")
        Run.objects.create(
            user=legacy,
            mode="planner",
            key=uuid4().hex,
            status="completed",
            elapsed_ms=123,
        )
    elif "--restored" in sys.argv:
        django.setup()
        restored()
    else:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            with host(sock) as port:
                from django.test import override_settings

                with override_settings(
                    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
                ):
                    exercise(port)
