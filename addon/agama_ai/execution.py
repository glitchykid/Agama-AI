"""Main-thread transaction for one bounded local modeling job."""

import hashlib
import re
import threading
import time

from .contract import VERSION, PlanError, parse_plan, require
from .inspector import inspect_object
from .modeling import HANDLERS, Job

MAX_SECONDS = 10


def execute_plan(context, job_id, payload, cancelled=None):
    """Return a JSON-compatible result. Reuse the job ID and exact bytes when retrying."""
    result = {"version": VERSION, "job_id": job_id if type(job_id) is str and len(job_id) <= 32 else None}
    job = None
    step = None
    deadline = time.monotonic() + MAX_SECONDS

    def checkpoint():
        if cancelled is not None and cancelled():
            raise PlanError("cancelled", "Generation cancelled")
        require(time.monotonic() <= deadline, "Job exceeded the time budget", "time_limit")

    try:
        require(threading.current_thread() is threading.main_thread(),
                "Run modeling tools on the Blender main thread", "wrong_thread")
        require(type(job_id) is str and re.fullmatch(r"[a-f0-9]{32}", job_id),
                "Expected a 32-character lowercase hexadecimal job ID", "invalid_job")
        commands = parse_plan(payload)
        digest = hashlib.sha256(payload).hexdigest()
        for collection in context.scene.collection.children_recursive:
            if collection.get("agama_job") == job_id:
                require(collection.get("agama_digest") == digest, "Job ID already used for another plan",
                        "job_conflict")
                return {**result, "status": "already_applied", "collection": collection.name}
        checkpoint()
        job = Job(job_id)
        steps = []
        for step, command in enumerate(commands):
            checkpoint()
            tool, args = command["tool"], command["args"]
            value = HANDLERS[tool](job, **args)
            entry = {"step": step, "tool": tool, "id": args.get("id", args.get("object"))}
            if value is not None:
                entry["inspection"] = value
            steps.append(entry)
        step = None
        checkpoint()
        context.scene.collection.children.link(job.root)
        depsgraph = context.evaluated_depsgraph_get()
        depsgraph.update()
        objects = []
        for obj in job.objects.values():
            checkpoint()
            objects.append(inspect_object(obj, depsgraph))
        checkpoint()
        job.root["agama_digest"] = digest
        return {**result, "status": "completed", "collection": job.root.name,
                "steps": steps, "objects": objects}
    except PlanError as exc:
        error = {"code": exc.code, "message": str(exc), "step": exc.step if exc.step is not None else step}
    except Exception as exc:
        error = {"code": "blender_error", "message": str(exc)[:240], "step": step}
    if job is not None:
        job.rollback()
    return {**result, "status": "error", "error": error}
