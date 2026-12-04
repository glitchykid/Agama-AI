"""Fixed loopback HTTP client, run in a separate bundled Python process (no bpy)."""

import http.client
import json
import os
from pathlib import Path
import re
import sys
import threading
import time

if __package__:
    from .contract import decode_json
else:
    # Isolated Python omits the script directory. Import only the shipped sibling validator.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from contract import decode_json

MAX_REPLY = 256 * 1024
ERRORS = {
    "memory_unavailable": "Private memory is unavailable. Check the PostgreSQL configuration",
    "memory_full": "Private memory is full. Delete old records before retrying",
    "stale_revision": "Rating changed. Review the current revision in the memory library",
    "needs_review": "Quality needs review. See the retained checkpoint report",
    "repair_budget": "Repair limit reached. See the quality report",
    "no_progress": "Repair stopped without progress. The previous geometry was retained",
    "invalid_request_review": "The model returned an invalid request assessment",
    "invalid_critique": "The vision model returned an invalid review",
    "cost_budget": "Task reached its estimated cost budget",
    "rates_required": "Set server input and output token rates for agent planning",
    "usage_missing": "Provider did not report token usage",
    "invalid_brief": "Check the dimensional brief and the selected part IDs",
    "task_timeout": "Task deadline exceeded",
    "iteration_budget": "Task reached its planning round limit",
    "subscription_required": "An active subscription is required. Open Billing and credits in your account",
    "insufficient_credits": "Available credits cannot cover this job reservation",
    "generation_limit": "The monthly generation limit has been reached",
    "credit_budget": "This job reached its reserved credit limit",
    "billing_review": "Provider usage is awaiting reconciliation",
    "account_login_required": "Reconnect your account in Blender",
    "pairing_required": "Check the development pairing token",
    "provider_mode_mismatch": "Select the mode configured on the server",
    "job_limit": "Server job limit reached. Try again later",
    "request_limit": "Too many requests. Try again later",
    "provider_credentials": "Check the provider key on the server",
    "provider_access": "Check the model and access permissions on the server",
    "provider_unreachable": "The server could not connect to the model provider",
    "provider_network": "Connection to the model provider was interrupted",
    "provider_http_error": "The provider rejected the request. Check the model and endpoint",
    "provider_response_invalid": "The provider returned an unsupported response",
    "model_created_no_mesh": "The model returned a plan without geometry",
    "unknown_job": "The server expired or lost this job",
    "provider_rate_limit": "Model provider rate limit reached",
    "provider_timeout": "Model provider timed out",
    "invalid_model_plan": "Model returned an invalid tool plan",
    "model_incomplete": "Model declined or stopped before completing the plan",
}


class NetworkError(ValueError):
    pass


def exchange(port, token, method, path, body=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=2.5)
    try:
        connection.request(method, path, body, {"Authorization": "Bearer " + token,
                           "Content-Type": "application/json", "Connection": "close"})
        response = connection.getresponse()
        data = response.read(MAX_REPLY + 1)
        if len(data) > MAX_REPLY:
            raise NetworkError("Server response exceeds the limit")
        try:
            value = decode_json(data)
        except (ValueError, RecursionError):
            raise NetworkError("Invalid server response") from None
        if not isinstance(value, dict):
            raise NetworkError("Invalid server response")
        if response.status not in (200, 202):
            detail = value.get("detail")
            message = ERRORS.get(detail) if isinstance(detail, str) else None
            raise NetworkError(message or f"Server returned HTTP {response.status}")
        return value
    finally:
        connection.close()


def run(request, token, port, stopped):
    key = request["job_id"]
    if not re.fullmatch(r"[a-f0-9]{32}", key) or type(port) is not int or not 1 <= port <= 65535:
        raise NetworkError("Invalid local connection settings")
    if "_rating" in request:
        rating = request["_rating"]
        if type(rating) is not int or not 1 <= rating <= 5:
            raise NetworkError("Invalid rating")
        return exchange(
            port,
            token,
            "PUT",
            "/v1/experience/" + key + "/rating",
            json.dumps({"rating": rating, "revision": 1}).encode(),
        )
    collection = "/v2/tasks" if "editing" in request or "revision" in request else "/v1/jobs"
    path = collection + "/" + key
    submission = path + "/feedback" if "revision" in request else collection
    body = json.dumps(request, ensure_ascii=False).encode()
    method = "POST"
    failures = 0
    deadline = time.monotonic() + 55
    try:
        while not stopped.is_set() and time.monotonic() < deadline:
            try:
                result = exchange(port, token, method, submission if method == "POST" else path,
                                  body if method == "POST" else None)
            except (OSError, http.client.HTTPException):
                failures += 1
                if failures > 2:
                    raise NetworkError("Cannot reach the local Agama AI server") from None
                stopped.wait(0.25 * failures)
                continue
            if result.get("job_id") != key:
                raise NetworkError("Server returned a different job")
            if result.get("status") != "planning":
                return result
            method = "GET"
            stopped.wait(0.65)
        raise NetworkError("Cancelled" if stopped.is_set() else "Planning deadline exceeded")
    finally:
        if stopped.is_set() or time.monotonic() >= deadline or failures > 2:
            try:
                exchange(port, token, "DELETE", path)
            except (ValueError, OSError, http.client.HTTPException):
                pass


def main():
    # Also bounds a broken peer that sends one byte per socket timeout indefinitely.
    watchdog = threading.Timer(65, os._exit, args=(1,))
    watchdog.daemon = True
    watchdog.start()
    try:
        config = json.loads(sys.stdin.buffer.readline(4097))
        if sys.argv[1] == "--cancel":
            if re.fullmatch(r"[a-f0-9]{32}", config["job_id"]):
                exchange(config["port"], config["token"], "DELETE", "/v2/tasks/" + config["job_id"])
            return
        request_path = Path(sys.argv[1])
        try:
            with request_path.open("rb") as source:
                payload = source.read(384*1024+1)
                if len(payload) > 384*1024:
                    raise NetworkError("Planning request too large")
                request = decode_json(payload)
        finally:
            request_path.unlink(missing_ok=True)
        stopped = threading.Event()

        def watch_parent():
            os.read(sys.stdin.fileno(), 1)
            stopped.set()

        threading.Thread(target=watch_parent, daemon=True).start()
        if "_render" in request:
            from raster import render
            try:
                request["images"].update(render(request.pop("_render")))
            except ValueError as exc:
                raise NetworkError(str(exc)) from None
        reply = run(request, config["token"], config["port"], stopped)
        output = {"result": reply}
    except NetworkError as exc:
        output = {"failure": str(exc)}
    except Exception:
        output = {"failure": "Local planning client failed"}
    sys.stdout.buffer.write(json.dumps(output, ensure_ascii=False).encode())
    watchdog.cancel()


if __name__ == "__main__":
    main()
