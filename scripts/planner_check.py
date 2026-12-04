"""Manage a disposable authenticated server for Blender integration tests."""

from contextlib import contextmanager
import http.client
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time


@contextmanager
def planning_server(mode, *, module="backend", overrides=None):
    if mode is None:
        yield {}
        return
    env = os.environ.copy()
    # A benchmark must not start account recovery or use the operator's cohort database.
    env.pop("AGAMA_PRIVATE_BETA", None)
    if env.get("AGAMA_TEST_PRIVATE_DB") != "1":
        for key in ("AGAMA_DATABASE_URL", "AGAMA_MEMORY_OWNER", "AGAMA_EXTRA_PAIRINGS"):
            env.pop(key, None)
    env.update(overrides or {})
    if mode == "live" and env.get("AGAMA_PROVIDER") not in ("openai", "compatible"):
        raise ValueError("Live check requires an explicitly configured openai or compatible provider")
    if mode == "demo":
        env["AGAMA_PROVIDER"] = "demo"
    token = secrets.token_hex(32)
    env["AGAMA_DEV_TOKEN"] = token
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    root = Path(__file__).resolve().parents[1]
    server = subprocess.Popen([sys.executable, "-m", module, "--port", str(port)], cwd=root, env=env,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        until = time.monotonic() + 15
        while time.monotonic() < until:
            if server.poll() is not None:
                raise RuntimeError("Development server failed to start. Check its configuration")
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
            try:
                conn.request("GET", "/v1/jobs/probe", headers={"Authorization": "Bearer " + token})
                if conn.getresponse().status == 404:
                    break
            except OSError:
                time.sleep(0.1)
            finally:
                conn.close()
        else:
            raise TimeoutError("Development server did not become ready")
        yield {"AGAMA_TEST_PORT": str(port), "AGAMA_TEST_PAIRING": token, "AGAMA_TEST_MODE": mode}
    finally:
        server.terminate()
        try:
            server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait()
