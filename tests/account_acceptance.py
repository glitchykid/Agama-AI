"""Real PostgreSQL, HTTP cookies/CSRF, mail messages and RFC 8628 client. Disposable DB only."""

from contextlib import contextmanager
import os
import json
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time

import httpx
import uvicorn

from addon.agama_ai.device_client import exchange
from backend.accounts.host import create


def ok(response, *codes):
    assert response.status_code in codes, (
        response.request.url.path.split("/")[:3],
        response.status_code,
    )
    return response


def form(client, url, **data):
    page = ok(client.get(url, follow_redirects=True), 200)
    csrf = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page.text)
    assert csrf, "Expected a CSRF-protected form"
    return client.post(page.url, data={**data, "csrfmiddlewaretoken": csrf[1]})


def register(client, email, password, **extra):
    from django.core import mail

    ok(
        form(
            client,
            "/account/signup/",
            email=email,
            password1=password,
            password2=password,
            **extra,
        ),
        302,
    )
    link = re.search(
        r"http://[^\s]+/account/confirm-email/[^\s]+", mail.outbox[-1].body
    )[0]
    ok(client.get("/account/"), 302)
    ok(form(client, link), 302)
    if client.get("/account/").status_code == 302:
        ok(form(client, "/account/login/", login=email, password=password), 302)
    assert email in ok(client.get("/account/"), 200).text


def approve(browser, code):
    confirm = ok(form(browser, "/account/oauth/device/", user_code=code), 302)
    ok(form(browser, confirm.headers["location"], action="accept"), 302)


def pair(browser, port):
    challenge = exchange("start", port)
    assert challenge["status"] == "waiting", challenge
    approve(browser, challenge["user_code"])
    reply = exchange("poll", port, challenge["device_code"])
    assert reply["status"] == "connected", reply
    assert exchange("poll", port, challenge["device_code"])["status"] == "failed"
    return {"Authorization": "Bearer " + reply["token"]}


@contextmanager
def host(sock):
    port = sock.getsockname()[1]
    server = uvicorn.Server(
        uvicorn.Config(
            create(port), access_log=False, proxy_headers=False, log_level="error"
        )
    )
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    try:
        for _ in range(120):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        yield port
    finally:
        server.should_exit = True
        thread.join(12)
        assert not thread.is_alive()


def check(blender):
    assert os.environ["AGAMA_TEST_PRIVATE_DB"] == "1"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        with host(sock) as port:
            from django.test import override_settings

            with override_settings(
                EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
            ):
                exercise(port, blender)


def installed_device(
    blender, port, browser, email=None, password=None, *, metered=False
):
    # Fresh Blender profile, public user code only across the simulated browser boundary.
    with tempfile.TemporaryDirectory() as tmp:
        notice = Path(tmp) / "code"
        proc = subprocess.Popen(
            [sys.executable, "scripts/check_blender.py", "--blender", blender],
            env=dict(
                os.environ,
                AGAMA_TEST_APPROVAL_FILE=str(notice),
                AGAMA_TEST_METERED="1" if metered else "0",
            ),
        )
        try:
            deadline = time.monotonic() + 90
            while (
                not notice.exists()
                and proc.poll() is None
                and time.monotonic() < deadline
            ):
                time.sleep(0.1)
            assert notice.exists(), (
                "Installed extension did not request browser approval"
            )
            if not metered and os.environ.get("AGAMA_TEST_ACCOUNT_BROWSER"):
                subprocess.run(
                    ["node", "web/scripts/check-account.mjs"],
                    check=True,
                    timeout=30,
                    input=json.dumps(
                        {
                            "port": port,
                            "email": email,
                            "password": password,
                            "code": notice.read_text(),
                        }
                    ),
                    text=True,
                )
            else:
                approve(browser, notice.read_text())
            assert proc.wait(timeout=60) == 0
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()


def exercise(port, blender):
    from django.contrib.auth import get_user_model
    from django.core.management import call_command
    from django.core import mail
    from oauth2_provider.models import AccessToken
    from backend.accounts.models import Run

    base = f"http://127.0.0.1:{port}"
    password = secrets.token_urlsafe(24)
    with (
        httpx.Client(base_url=base, trust_env=False) as a,
        httpx.Client(base_url=base, trust_env=False) as b,
    ):
        ok(a.get("/account/"), 302)
        ok(a.get("/account/", headers={"host": "untrusted.invalid"}), 403)
        ok(a.get("/account/", headers={"forwarded": "for=127.0.0.1"}), 403)
        ok(a.get("/v1/jobs/test", headers={"authorization": "Bearer " + "x" * 48}), 401)
        ok(a.get("/private-page-that-does-not-exist"), 404)
        register(a, "alice@example.invalid", password)
        register(b, "bob@example.invalid", password)
        with httpx.Client(base_url=base, trust_env=False) as other:
            ok(
                form(
                    other,
                    "/account/login/",
                    login="alice@example.invalid",
                    password=password,
                ),
                302,
            )
            ok(other.get("/account/"), 200)
            ok(form(a, "/account/sessions/"), 302)
            ok(other.get("/account/"), 302)
        ok(
            b.post(
                "/account/delete/", data={"password": password, "confirm": "delete"}
            ),
            403,
        )
        ok(b.get("/account/service/"), 403)
        alice = get_user_model().objects.get(email="alice@example.invalid")
        call_command("support_role", "grant", alice.email)
        ok(a.get("/account/service/"), 200)
        call_command("support_role", "remove", alice.email)
        ok(a.get("/account/service/"), 403)
        refused = exchange("start", port)
        assert (
            exchange("poll", port, refused["device_code"])["status"]
            == "authorization_pending"
        )
        confirm = ok(
            form(b, "/account/oauth/device/", user_code=refused["user_code"]), 302
        )
        ok(form(b, confirm.headers["location"], action="deny"), 302)
        assert (
            exchange("poll", port, refused["device_code"])["status"] == "access_denied"
        )
        ta, tb = pair(a, port), pair(b, port)
        assert not AccessToken.objects.exclude(token="").exists()
        key = secrets.token_hex(16)
        spec = {
            "job_id": key,
            "mode": "demo",
            "prompt": "An account fixture",
            "inspection": [],
        }
        ok(a.post("/v1/jobs", json=spec), 401)
        ok(a.post("/v1/jobs", headers=ta, json=spec), 202)
        ok(a.post("/v1/jobs", headers=ta, json=spec), 202)
        for _ in range(80):
            if Run.objects.filter(user=alice, key=key, status="completed").exists():
                break
            time.sleep(0.05)
        assert Run.objects.filter(user=alice, key=key, status="completed").count() == 1
        ok(b.get("/v1/jobs/" + key, headers=tb), 404)
        ok(b.delete("/v1/jobs/" + key, headers=tb), 404)
        assert key in a.get("/account/").text and key not in b.get("/account/").text
        task = {
            "job_id": secrets.token_hex(16),
            "mode": "brief",
            "prompt": "Box: part cube 1x1x1 at 0,0,0",
            "editing": False,
            "observation": [],
        }
        ok(a.post("/v2/tasks", headers=ta, json=task), 202)
        ok(b.get("/v2/tasks/" + task["job_id"], headers=tb), 404)
        ok(a.delete("/v2/tasks/" + task["job_id"], headers=ta), 200)
        assert Run.objects.filter(
            user=alice, key=task["job_id"], status="cancelled"
        ).exists()
        device = AccessToken.objects.get(user=alice)
        csrf = b.cookies.get("agama_csrf")
        path = f"/account/devices/{device.pk}/revoke/"
        ok(b.post(path, data={"csrfmiddlewaretoken": csrf}), 404)
        ok(a.post(path, data={"csrfmiddlewaretoken": a.cookies.get("agama_csrf")}), 302)
        ok(a.get("/v1/jobs/" + key, headers=ta), 401)
        installed_device(blender, port, a, alice.email, password)
        assert not AccessToken.objects.filter(user=alice).exists()
        ok(form(b, "/account/password/reset/", email="bob@example.invalid"), 302)
        reset = re.search(
            r"http://[^\s]+/account/password/reset/key/[^\s]+", mail.outbox[-1].body
        )[0]
        new_pw = secrets.token_urlsafe(24)
        ok(form(b, reset, password1=new_pw, password2=new_pw), 302)
        ok(b.get("/v1/jobs/" + key, headers=tb), 401)
        ok(form(a, "/account/logout/"), 302)
        ok(a.get("/account/"), 302)
        ok(form(a, "/account/login/", login=alice.email, password=password), 302)
        ta = pair(a, port)
        from django.db import connection
        from backend.experience import Store

        store = Store(os.environ["AGAMA_DATABASE_URL"])
        owner = f"acct:{alice.pk}"
        with store.transaction(owner) as conn:
            conn.execute(
                "INSERT INTO agama_strategy VALUES (%s, 'check', '{}')", (owner,)
            )
            conn.execute(
                "INSERT INTO agama_episode(owner,task,category,compatibility,strategy_key,evidence,eligible) "
                "VALUES (%s,%s,'fixture','test','check','{}',false)",
                (owner, key),
            )
        ok(
            a.post(
                "/account/delete/",
                data={
                    "csrfmiddlewaretoken": a.cookies.get("agama_csrf"),
                    "password": "incorrect",
                    "confirm": "delete",
                },
            ),
            400,
        )
        ok(
            a.post(
                "/account/delete/",
                data={
                    "csrfmiddlewaretoken": a.cookies.get("agama_csrf"),
                    "password": password,
                    "confirm": "delete",
                },
            ),
            302,
        )
        ok(a.get("/v1/jobs/" + key, headers=ta), 401)
        assert not Run.objects.filter(user_id=alice.pk).exists()
        assert get_user_model().objects.filter(email="bob@example.invalid").exists()
        with store.transaction() as conn:
            conn.execute("SELECT set_config('agama.owner', %s, true)", (owner,))
            assert not conn.execute("SELECT task FROM agama_episode").fetchall()
            assert not conn.execute(
                "SELECT strategy_key FROM agama_strategy"
            ).fetchall()
        connection.close()
        for _ in range(92):
            response = b.post(
                "/account/oauth/token/", data={"grant_type": "unsupported"}
            )
            if response.status_code == 429:
                break
        ok(response, 429)
    print(
        "ACCOUNT ACCEPTANCE PASSED: verification, recovery, roles, usage, isolation, device revocation and erasure"
    )


if __name__ == "__main__":
    check(sys.argv[1])
