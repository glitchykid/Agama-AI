"""Geometry-aware task planning for a language model or a dimensional assembly brief."""

import json
import re
from pathlib import Path

from contracts.v2.agent_contract import deviations, positive_vec, validate_targets
from contracts.v1.contract import PlanError
from .providers import Reply, V1

GUIDE = (Path(__file__).resolve().parents[1] / "contracts/v2/planner.md").read_text(encoding="utf-8")
INSTRUCTIONS = GUIDE + "\nBase tool argument reference:\n" + (V1 / "README.md").read_text(encoding="utf-8")


def command(tool, **args):
    return {"tool": tool, "args": args}


def dimensions(text):
    values = [float(x) for x in text.split("x")]
    positive_vec(values)
    return values


def assembly(brief, observed):
    resize = re.fullmatch(r"resize ([a-z][a-z0-9_]*) to ([\d.x]+)", brief.strip(), re.I)
    if resize:
        key = resize[1].lower()
        row = next((r for r in observed if r["id"] == key), None)
        if row is None:
            raise PlanError("invalid_brief", "Select an asset containing the named part")
        return [{"id": key, "center": row["center"], "size": dimensions(resize[2]), "mirror_of": None}], {}
    parts = []
    shapes = {}
    for entry in brief.partition(":")[2].split(";"):
        match = re.fullmatch(
            r"([a-z][a-z0-9_]*) (cube|cylinder) ([\d.x]+) at ([-\d.,]+)(?: mirror ([a-z][a-z0-9_]*))?",
            entry.strip(),
        )
        if not match:
            raise PlanError("invalid_brief", "Use name: part cube XxYxZ at X,Y,Z; ...")
        key, shape, size, center, mirror = match.groups()
        parts.append(
            {
                "id": key,
                "size": dimensions(size),
                "center": [float(x) for x in center.split(",")],
                "mirror_of": mirror,
            }
        )
        shapes[key] = shape
    validate_targets(parts)
    return parts, shapes


def dimensional_decision(state):
    """Solve the declared bounds from measurements. Asset names never select a generator."""
    rows = {r["id"]: r for r in state["observation"]}
    targets, shapes = assembly(state["prompt"], state["initial"])
    missing = [t for t in targets if t["id"] not in rows]
    commands = []
    if missing:
        stage, reason = "blockout", "Lay out the requested part primitives."
        for t in missing:
            commands.append(command("primitive.create", id=t["id"], shape=shapes[t["id"]]))
            commands.append(
                command(
                    "object.transform",
                    object=t["id"],
                    location=t["center"],
                    scale=[max(0.1, round(d, 1)) for d in t["size"]],
                    rotation_deg=[0] * 3,
                )
            )
    elif not state["history"] or state["issues"] or not state["detailed"]:
        stage = "repair" if state["issues"] else "detail"
        reason = (
            "Fit the parts to their measured extents." if state["issues"] else "Finish the exposed edges."
        )
        for target in targets:
            key = target["id"]
            r = rows[key]
            if deviations([dict(target, mirror_of=None)], [r]) or not state["history"]:
                if min(r["size"]) <= 0:
                    raise PlanError("invalid_brief", "Cannot resize a flat part with this solver")
                commands.append(
                    command(
                        "object.transform",
                        object=key,
                        location=[a + b - c for a, b, c in zip(r["location"], target["center"], r["center"])],
                        scale=[a * b / c for a, b, c in zip(r["scale"], target["size"], r["size"])],
                        rotation_deg=r["rotation"],
                    )
                )
            if stage == "detail":
                if r["kind"] == "MESH" and not r["modified"]:
                    commands.append(command("modifier.bevel", object=key, width=0.015, segments=2))
                elif not commands:
                    commands.append(
                        command(
                            "object.transform",
                            object=key,
                            location=r["location"],
                            scale=r["scale"],
                            rotation_deg=r["rotation"],
                        )
                    )
    else:
        stage, reason = "finish", "Measured part bounds meet the dimensional brief."
    parts = [t["id"] for t in targets]
    steps = [] if stage == "finish" else [{"stage": stage, "parts": parts, "goal": reason}]
    if stage in ("blockout", "repair") and not state["detailed"]:
        steps.append(
            {"stage": "detail", "parts": parts, "goal": "Finish the exposed edges after fitting the parts."}
        )
    return {
        "stage": stage,
        "reason": reason,
        "targets": [] if state["targets"] else targets,
        "steps": steps,
        "commands": commands,
    }


async def decide(provider, cfg, state, remaining):
    if cfg.provider == "demo":
        return Reply(json.dumps(dimensional_decision(state)), 0, 0)
    if cfg.input_rate is None or cfg.output_rate is None:
        raise PlanError("rates_required", "Configure input and output rates for agent planning")
    content = json.dumps(state, ensure_ascii=False, separators=(",", ":"))
    # Conservative byte-based input reservation plus chat framing and capped model output.
    reserve = (
        (len(INSTRUCTIONS.encode()) + len(content.encode()) + 512) * cfg.input_rate + 4096 * cfg.output_rate
    ) / 1_000_000
    if reserve > remaining:
        raise PlanError("cost_budget", "Remaining estimated USD budget is too small for another call")
    return await provider.complete(INSTRUCTIONS, content)
