"""Rehearse a single-worker cutover and application rollback on the restored test database."""

from pathlib import Path
import socket
import subprocess
import sys
import time
import zipfile

import httpx

from release_package import BETA_COMMIT


def probe(checkout, env, port):
    command = [sys.executable, "-E", "-m", "backend", "--beta", "--port", str(port)]
    worker = subprocess.Popen(
        command,
        cwd=checkout,
        env=env,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=3
        ) as client:
            for _ in range(80):
                if worker.poll() is not None:
                    raise RuntimeError("Candidate host exited during startup")
                try:
                    response = client.get("/account/login/")
                except httpx.ConnectError:
                    time.sleep(0.15)
                    continue
                if (
                    response.status_code != 200
                    or "csrfmiddlewaretoken" not in response.text
                ):
                    raise RuntimeError("Unexpected account health response")
                break
            else:
                raise RuntimeError("Host readiness timed out")
            if client.get("/v1/jobs/drill").status_code != 401:
                raise RuntimeError("Modeling API lost its account boundary")
            if "invitation" not in client.get("/account/signup/").text.lower():
                raise RuntimeError("Private admission unavailable")
    finally:
        if worker.poll() is None:
            worker.terminate()
        try:
            worker.wait(timeout=10)
        except subprocess.TimeoutExpired:
            worker.kill()
            worker.wait()


def rehearse(root: Path, folder: Path, env):
    if env.get("AGAMA_TEST_PRIVATE_DB") != "1" or env.get("AGAMA_PROVIDER") != "demo":
        raise ValueError("A disposable beta database and demo provider are required")
    baseline = folder / "beta-code"
    archive = folder / "beta-source.zip"
    subprocess.run(
        [
            "git",
            "archive",
            "--format=zip",
            "-o",
            archive,
            BETA_COMMIT,
            "backend",
            "contracts",
            "addon",
            "tests",
        ],
        check=True,
        cwd=root,
    )
    with zipfile.ZipFile(archive) as src:
        src.extractall(baseline)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    for checkout in (root, baseline, root):
        subprocess.run(
            [sys.executable, "-E", "-m", "backend.accounts", "migrate", "--check"],
            check=True,
            cwd=checkout,
            env=env,
            timeout=30,
        )
        probe(checkout, env, port)
        subprocess.run(
            [sys.executable, "-E", "-m", "tests.beta_acceptance", "--restored"],
            check=True,
            cwd=checkout,
            env=env,
            timeout=30,
        )
    print(
        "SERVICE ROLLBACK PASSED: candidate, beta, candidate on the restored database",
        flush=True,
    )
