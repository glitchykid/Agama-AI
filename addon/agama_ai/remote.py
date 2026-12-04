"""IPC for the fixed HTTP helper and validation of the v1 server response."""

import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .contract import PlanError, decode_json, fields, parse_plan, require
from .transport import ERRORS, MAX_REPLY


def worker(argument, output, *, script="transport.py"):
    env = {k: v for k, v in os.environ.items() if k.upper() in
               {"SYSTEMROOT", "WINDIR", "TMP", "TEMP", "TMPDIR", "LANG", "LC_ALL", "LD_LIBRARY_PATH",
                "DYLD_LIBRARY_PATH", "PATH"}}
    return subprocess.Popen([sys.executable, "-I", "-B", str(Path(__file__).with_name(script)), argument],
                            stdin=subprocess.PIPE, stdout=output, stderr=subprocess.DEVNULL, env=env,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def cancel_task(key, token, port):
    process = worker("--cancel", subprocess.DEVNULL)
    with process.stdin as pipe:
        pipe.write(json.dumps({"job_id": key, "token": token, "port": port}).encode() + b"\n")


class PlanningProcess:
    def __init__(self, request, token, port):
        payload = json.dumps(request, ensure_ascii=False, separators=(",", ":")).encode()
        require(len(payload) <= (384*1024 if "images" in request else 32768), "Planning request too large")
        self.output = tempfile.TemporaryFile()
        self.request_path = None
        try:
            # Keep even a full observation off the UI thread's bounded stdin pipe.
            with tempfile.NamedTemporaryFile(prefix="agama-request-", delete=False) as pending:
                self.request_path = Path(pending.name)
                pending.write(payload)
            message = json.dumps({"token": token, "port": port}).encode() + b"\n"
            self.process = worker(str(self.request_path), self.output)
            self.process.stdin.write(message)
            self.process.stdin.flush()
        except (OSError, ValueError):
            if hasattr(self, "process"):
                self.process.stdin.close()
                self.process.terminate()
            self.output.close()
            if self.request_path:
                self.request_path.unlink(missing_ok=True)
            raise PlanError("client_start", "Could not start the bundled Python client") from None

    def close(self):
        # EOF requests server-side cancellation. Releasing this handle never waits for HTTP.
        self.process.stdin.close()
        self.output.close()
        try:
            self.request_path.unlink(missing_ok=True)
        except PermissionError:
            pass  # On Windows the worker may still have the file open. It unlinks after reading.

    def read(self):
        self.output.seek(0)
        data = self.output.read(MAX_REPLY + 1)
        if self.process.returncode or len(data) > MAX_REPLY:
            raise PlanError("network_error", "Local planning client failed")
        try:
            wrapper = decode_json(data)
        except (ValueError, RecursionError):
            raise PlanError("network_error", "Malformed planning response") from None
        if type(wrapper) is dict and "failure" in wrapper:
            raise PlanError("network_error", str(wrapper["failure"])[:120])
        fields(wrapper, ("result",))
        return wrapper["result"]


def validate_reply(value, job_id, mode):
    fields(value, ("version", "job_id", "status", "provider", "model", "plan", "error", "usage"))
    require(type(value["version"]) is int and value["version"] == 1 and value["job_id"] == job_id,
            "Unexpected response version or job ID")
    allowed = ("demo",) if mode == "demo" else ("openai", "compatible")
    require(value["provider"] in allowed and type(value["model"]) is str and 0 < len(value["model"]) <= 200,
            "Unexpected model provider")
    usage = value["usage"]
    fields(usage, ("input_tokens", "output_tokens", "elapsed_ms", "estimated_usd"))
    for name in ("input_tokens", "output_tokens"):
        n = usage[name]
        require(n is None or type(n) is int and 0 <= n <= 10_000_000, "Invalid token count")
    require(type(usage["elapsed_ms"]) is int and 0 <= usage["elapsed_ms"] <= 3_600_000, "Invalid duration")
    cost = usage["estimated_usd"]
    require(cost is None or type(cost) in (float, int) and 0 <= cost <= 20_000_000 and math.isfinite(cost),
            "Invalid cost estimate")
    if value["status"] in ("failed", "cancelled"):
        code = value["error"]
        require(code is None or type(code) is str and len(code) <= 64, "Invalid server error")
        raise PlanError("planning_failed", ERRORS.get(code, code or "Cancelled"))
    require(value["status"] == "completed" and value["error"] is None and type(value["plan"]) is str,
            "Expected a completed modeling plan")
    try:
        payload = value["plan"].encode()
    except UnicodeError:
        raise PlanError("invalid_plan", "Invalid plan encoding") from None
    commands = parse_plan(payload)
    require(any(c["tool"] in ("mesh.create", "primitive.create") for c in commands), "Plan creates no mesh")
    return payload, usage
