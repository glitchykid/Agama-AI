"""Measure one public brief using the installed extension's ordinary live operator."""

import json
import os
from pathlib import Path
import sys
import time

import bpy
from bl_ext.user_default.agama_ai import agent_engine, ui
from bl_ext.user_default.agama_ai.transport import exchange

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from research.modeling import catalog, evidence


def write(folder, name, value):
    (folder / name).write_text(
        json.dumps(value, indent=2, allow_nan=False), encoding="utf-8"
    )


def run(folder):
    settings = json.loads((folder / "run.json").read_bytes())
    case = catalog.CASES[settings["case"]]
    session = bpy.context.window_manager.agama_session
    session.mode = "AGENT"
    session.dev_pairing = True
    session.token = os.environ["AGAMA_TEST_PAIRING"]
    session.port = int(os.environ["AGAMA_TEST_PORT"])
    session.prompt = case["prompt"]
    session.visual = settings["vision"]
    session.review_stage = "first"
    session.recall = settings["memory"]
    session.category = settings["category"]
    session.capture = False
    operations = []
    step = ui.agent_step

    def observe(ctx, state, job, reply):
        decision = reply.get("decision")
        row = {
            "revision": reply.get("revision"),
            "status": reply.get("status"),
            "decision": decision,
            "memory": reply.get("memory"),
            "error": reply.get("error"),
        }
        row["corrective"] = bool(
            decision
            and reply["assessment"]["repairs"] > job.assessment.get("repairs", 0)
        )
        operations.append(row)
        write(folder, "operations.json", operations)
        if row["corrective"] and not settings["repair"]:
            row["vetoed"] = True
            raise ValueError("Repair stage disabled for this comparison")
        try:
            return step(ctx, state, job, reply)
        finally:
            audit = next(
                (
                    a
                    for a in reversed(job.audits)
                    if decision and a["revision"] == row["revision"]
                ),
                {},
            )
            row["accepted"] = audit.get("accepted")
            row.update(
                execution_error=job.error,
                observation=job.observation,
                outcome=job.outcome,
            )
            write(folder, "operations.json", operations)

    started = time.monotonic()
    ui.agent_step = observe
    task = None
    error = None
    try:
        if bpy.ops.agama.request_plan() != {"FINISHED"}:
            raise ValueError(session.detail)
        task = ui._pending
        while ui._pending:
            if time.monotonic() - started > 185:
                raise TimeoutError("Generation deadline reached")
            ui.poll_result()
            time.sleep(0.05)
        if session.failed:
            error = session.detail
    except (ValueError, RuntimeError, TimeoutError) as exc:
        error = str(exc)
    finally:
        ui.agent_step = step
        ui.stop_pending()
    seconds = time.monotonic() - started
    write(folder, "operations.json", operations)
    root = agent_engine.root_for(bpy.context.scene, task.asset) if task else None
    metrics = evidence.inspect(
        bpy.context,
        list(agent_engine.owned(bpy.context.scene, root).values()) if root else [],
        case,
    )
    snapshot = {}
    if task:
        try:
            snapshot = exchange(
                session.port, session.token, "GET", "/v2/tasks/" + task.job_id
            )
        except (ValueError, RuntimeError, OSError):
            pass
    metrics.update(
        seconds=seconds,
        blender=bpy.app.version_string,
        error=error,
        outcome=task.outcome if task else "failed",
        usage=snapshot.get("usage", task.usage if task else {}),
        audits=task.audits if task else [],
        assessment=task.assessment if task else {},
        visual_review=task.visual_review if task else None,
        memory=snapshot.get("memory"),
        applied_repairs=sum(
            row["corrective"] and row.get("accepted") is True for row in operations
        ),
        execution_errors=sum(
            bool(r.get("execution_error")) for r in operations if r["decision"]
        ),
    )
    write(folder, "technical.json", metrics)
    evidence.studio(folder, root, metrics)


if __name__ == "__main__":
    run(Path(sys.argv[sys.argv.index("--") + 1]))
