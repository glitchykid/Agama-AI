"""Disposable PostgreSQL and HTTP billing scenario. The model server returns synthetic usage."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import sys
import threading
import time
from unittest.mock import patch
from uuid import uuid4

import httpx

from tests.account_acceptance import host, installed_device, ok, pair, register

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def model():
    class Fixture(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.path == "/v1/chat/completions"
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            prompt = json.loads(data["messages"][1]["content"])
            self.server.calls += 1
            if "history" in prompt:
                from backend.task_planner import dimensional_decision

                result = (
                    json.dumps(dimensional_decision(prompt))
                    if prompt["history"]
                    else "{}"
                )
            else:
                result = (ROOT / "contracts/v1/example.json").read_text(
                    encoding="utf-8"
                )
            if prompt.get("request") == "invalid plan":
                result = "{}"
            usage = (
                {}
                if prompt.get("request") == "unknown"
                else {"prompt_tokens": 1100, "completion_tokens": 300}
            )
            body = json.dumps(
                {
                    "choices": [
                        {"message": {"content": result}, "finish_reason": "stop"}
                    ],
                    "usage": usage,
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        server.calls = 0
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def wait_for(predicate):
    for _ in range(150):
        if predicate():
            return
        time.sleep(0.04)
    raise AssertionError("Expected durable billing state")


def post(client, path, **data):
    return client.post(
        path, data={**data, "csrfmiddlewaretoken": client.cookies.get("agama_csrf")}
    )


def check(blender=None):
    assert os.environ["AGAMA_TEST_PRIVATE_DB"] == "1"
    with model() as upstream, socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        with (
            patch.dict(
                os.environ,
                AGAMA_PROVIDER="compatible",
                AGAMA_MODEL="billing-fixture",
                AGAMA_BASE_URL=f"http://127.0.0.1:{upstream.server_port}/v1",
                AGAMA_PROVIDER_KEY="",
                AGAMA_INPUT_USD_PER_M="1",
                AGAMA_OUTPUT_USD_PER_M="2",
            ),
            host(sock) as port,
        ):
            from django.test import override_settings

            with override_settings(
                EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
            ):
                lifecycle(port, upstream, blender)


def lifecycle(port, upstream, blender):
    from django.core.management import call_command
    from django.utils import timezone
    from backend.billing.models import (
        Entry,
        Receipt,
        Reservation,
        SandboxDelivery,
        Subscription,
    )
    from backend.billing.provider import encoded, sandbox
    from backend.billing.ledger import balances
    from backend.billing.reports import cost_report
    from backend.billing.subscriptions import issue, tick

    base = f"http://127.0.0.1:{port}"
    path = "/account/billing/"
    with (
        httpx.Client(base_url=base, trust_env=False) as a,
        httpx.Client(base_url=base, trust_env=False) as b,
    ):
        register(a, "paid@example.invalid", secrets.token_urlsafe(20))
        register(b, "unpaid@example.invalid", secrets.token_urlsafe(20))
        ta, tb = pair(a, port), pair(b, port)
        spec = {
            "job_id": uuid4().hex,
            "mode": "live",
            "prompt": "paid fixture",
            "inspection": [],
        }
        ok(a.post("/v1/jobs", json=spec, headers=ta), 402)
        assert upstream.calls == 0
        checkout = ok(post(a, path + "start/", plan="sample-a"), 302).headers[
            "location"
        ]
        ok(b.get(checkout), 404)
        ok(a.post(checkout, data={"action": "paid"}), 403)
        ok(post(a, checkout, action="failed"), 302)
        sub = Subscription.objects.get(user__email="paid@example.invalid")
        assert sub.state == "past_due" and not sub.cycle_set.exists()

        def portal(action, **data):
            ticket = ok(post(a, path + "start/", mode="portal"), 302).headers[
                "location"
            ]
            ok(post(a, ticket, action=action, **data), 302)

        portal("paid")
        cycle = sub.cycle_set.get()
        assert balances(cycle) == (640, 0)
        delivery = SandboxDelivery.objects.get(subscription=sub, revision=2)
        payload = encoded(delivery.payload)
        hook = path + "webhook/"

        def notify(body, signature):
            return a.post(hook, content=body, headers={"Agama-Signature": signature})

        ok(notify(payload, "invalid"), 403)
        ok(notify(payload, sandbox.sign(payload, int(time.time()) - 360)), 403)
        ok(notify(payload + b" ", sandbox.sign(payload)), 403)
        ok(notify(payload, sandbox.sign(payload)), 204)
        future = encoded(
            {**delivery.payload, "id": str(uuid4()), "revision": 4, "action": "change"}
        )
        ok(notify(future, sandbox.sign(future)), 409)
        conflict = encoded({**delivery.payload, "action": "failed"})
        ok(notify(conflict, sandbox.sign(conflict)), 409)
        assert (
            Receipt.objects.filter(subscription=sub).count() == 2
            and Entry.objects.filter(cycle=cycle).count() == 1
        )
        ok(b.post("/v1/jobs", json=spec, headers=tb), 402)
        ok(a.post("/v1/jobs", json={**spec, "credits": 99999}, headers=ta), 422)
        ok(a.post("/v1/jobs", json=spec, headers=ta), 202)
        ok(a.post("/v1/jobs", json=spec, headers=ta), 202)
        lookup = Reservation.objects.filter(run__key=spec["job_id"])
        wait_for(lambda: lookup.filter(state="settled").exists())
        assert (
            lookup.get().charged == 2
            and balances(cycle) == (638, 0)
            and upstream.calls == 1
        )
        assert cost_report()["cost"] == Decimal("0.0017")
        assert (
            spec["job_id"] in a.get(path).text
            and spec["job_id"] not in b.get(path).text
        )
        ok(a.get(path + "report/"), 403)
        call_command("support_role", "grant", sub.user.email, billing=True)
        report = ok(a.get(path + "report/"), 200).text
        assert "0.00170000" in report and "93.20" in report

        task = {
            "job_id": uuid4().hex,
            "mode": "agent",
            "prompt": "Box: part cube 1x1x1 at 0,0,0",
            "observation": [],
            "editing": False,
        }
        ok(a.post("/v2/tasks", json=task, headers=ta), 202)
        wait_for(
            lambda: a.get("/v2/tasks/" + task["job_id"], headers=ta).json()["status"]
            == "awaiting_blender"
        )
        assert balances(cycle) == (126, 512)
        ok(a.delete("/v2/tasks/" + task["job_id"], headers=ta), 200)
        assert Reservation.objects.get(
            run__key=task["job_id"]
        ).charged == 3 and balances(cycle) == (635, 0)

        spec.update(job_id=uuid4().hex, prompt="unknown")
        ok(a.post("/v1/jobs", json=spec, headers=ta), 202)
        wait_for(
            lambda: Reservation.objects.filter(
                run__key=spec["job_id"], state="review"
            ).exists()
        )
        call = Reservation.objects.get(run__key=spec["job_id"]).inference_set.get()
        assert balances(cycle) == (603, 32) and cost_report()["contribution"] is None
        for _ in range(2):
            call_command(
                "reconcile_usage",
                call.pk,
                inputs=400,
                outputs=20,
                evidence="disposable-test-receipt",
            )
        assert balances(cycle) == (634, 0) and cost_report()["cost"] == Decimal(
            "0.00554"
        )
        assert cost_report()["contribution"] == Decimal("7.99446")
        if blender:
            installed_device(blender, port, a, metered=True)
            assert balances(cycle) == (632, 0)
        invalid = {**spec, "job_id": uuid4().hex, "prompt": "invalid plan"}
        ok(a.post("/v1/jobs", json=invalid, headers=ta), 202)
        wait_for(
            lambda: Reservation.objects.filter(
                run__key=invalid["job_id"],
                run__status="failed",
                state="settled",
                charged=2,
            ).exists()
        )
        portal("change", plan="sample-b")
        assert cycle.plan == "sample-a"
        portal("cancel")
        portal("resume")
        tick(cycle.end)
        sub.refresh_from_db()
        renewed = sub.cycle_set.order_by("-start").first()
        assert renewed.plan == "sample-b" and balances(renewed) == (2048, 0)
        tick(renewed.end, decline=True)
        sub.refresh_from_db()
        assert sub.state == "past_due" and sub.cycle_set.count() == 2
        assert (
            a.post(
                "/v1/jobs", json={**spec, "job_id": uuid4().hex}, headers=ta
            ).status_code
            == 402
        )
        # Advance the test clock consistently after the simulated failure.
        recovered = renewed.end + timedelta(days=1)
        issue(sub.id, sub.revision, "paid", "sample-b", uuid4(), recovered)
        sub.refresh_from_db()
        issue(sub.id, sub.revision, "cancel", "sample-b", uuid4(), recovered)
        tick(sub.due)
        sub.refresh_from_db()
        assert sub.state == "ended" and sub.cycle_set.count() == 3
        assert not SandboxDelivery.objects.filter(delivered=False).exists()
        # Isolated concurrency scenario uses the real clock and independent PostgreSQL connections.
        contention(timezone.now())
        recovery(timezone.now())
    print(
        "BILLING ACCEPTANCE PASSED: signed renewal, failed payment, portal, retries, metering, reconciliation, isolation and concurrent spending"
    )


def contention(now):
    from django.contrib.auth import get_user_model
    from django.db import close_old_connections, transaction
    from backend.accounts.models import Run
    from backend.billing.ledger import balances, reserve, settle
    from backend.billing.models import Reservation, Subscription
    from backend.billing.provider import BillingError
    from backend.billing.subscriptions import issue
    from backend.settings import Settings

    sub = Subscription.objects.create(
        user=get_user_model().objects.create_user("parallel-billing")
    )
    issue(sub.pk, 0, "paid", "sample-a", uuid4(), now - timedelta(seconds=1))
    cycle = sub.cycle_set.get()
    cfg = Settings.from_env(accounts=True)
    barrier = threading.Barrier(2)

    def attempt(mode, synchronize=False):
        close_old_connections()
        try:
            if synchronize:
                barrier.wait(timeout=5)
            with transaction.atomic():
                run = Run.objects.create(
                    user_id=sub.user_id, mode=mode, key=uuid4().hex
                )
                return reserve(run, cfg).pk
        except BillingError as exc:
            return str(exc)
        finally:
            close_old_connections()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: attempt("agent", True), range(2)))
    assert results.count("insufficient_credits") == 1 and balances(cycle) == (128, 512)
    held = next(i for i in results if isinstance(i, int))
    # Repeated terminal notifications cannot credit a reservation twice.
    with ThreadPoolExecutor(max_workers=2) as pool:

        def finish(_):
            try:
                settle(held)
            finally:
                close_old_connections()

        list(pool.map(finish, range(2)))
    assert balances(cycle) == (640, 0)
    for _ in range(9):
        settle(attempt("planner"))
    assert (
        attempt("planner") == "generation_limit"
        and Reservation.objects.filter(cycle=cycle).count() == 10
    )


def recovery(now):
    from asgiref.sync import async_to_sync
    from django.contrib.auth import get_user_model
    from backend.accounts.bridge import recover
    from backend.accounts.models import Run
    from backend.billing.ledger import balances, before_call, measured, reserve
    from backend.billing.models import Subscription, SandboxDelivery
    from backend.billing.subscriptions import following_month, issue, tick
    from backend.settings import Settings

    user = get_user_model().objects.create_user("restart-billing")
    sub = Subscription.objects.create(user=user)
    event = uuid4()
    with patch("backend.billing.subscriptions.deliver", side_effect=OSError):
        try:
            issue(sub.pk, 0, "paid", "sample-a", event, now - timedelta(seconds=1))
        except OSError:
            pass
    assert (
        not sub.cycle_set.exists()
        and SandboxDelivery.objects.filter(pk=event, delivered=False).exists()
    )
    tick(now)
    tick(now)
    cycle = sub.cycle_set.get()
    assert balances(cycle) == (640, 0)

    def hold():
        run = Run.objects.create(user=user, mode="planner", key=uuid4().hex)
        return reserve(run, Settings.from_env(accounts=True))

    empty, known, uncertain = hold(), hold(), hold()
    measured(known.pk, before_call(known.pk, 2000), 100, 50)
    unknown = before_call(uncertain.pk, 2000)
    async_to_sync(recover)()
    async_to_sync(recover)()
    assert Run.objects.filter(user=user, status="interrupted").count() == 3
    assert balances(cycle) == (607, 32)
    measured(uncertain.pk, unknown, 0, 0, "fixture confirmed no usage")
    empty.refresh_from_db()
    assert empty.state == "settled" and balances(cycle) == (639, 0)
    january = now.replace(year=2028, month=1, day=31)
    february = following_month(january, 31)
    assert february.day == 29 and following_month(february, 31).day == 31


if __name__ == "__main__":
    check(*sys.argv[1:])
