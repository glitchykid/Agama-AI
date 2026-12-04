"""Geometry-aware task planning for a language model or a dimensional assembly brief."""

import json
import re
from pathlib import Path

from contracts.v2.agent_contract import deviations, positive_vec, validate_targets
from contracts.v1.contract import PlanError
from contracts.v2.quality import assess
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
    if shapes and state.get("quality_requested"):
        for target in targets:
            target["base_shape"] = shapes[target["id"]]
    missing = [t for t in targets if t["id"] not in rows]
    limit = state.get("triangle_budget")
    faults = assess(targets, state["observation"], limit)
    original_ids = {r["id"] for r in state["initial"]}
    commands = []
    if missing:
        stage, reason = "blockout", "Lay out the requested part primitives."
        for t in missing:
            scale = [max(0.1, round(d, 1)) for d in t["size"]]
            for strategy in state.get("reviewed_strategies", []):
                unit = strategy["measured_unit_extents"].get(shapes[t["id"]])
                if unit:
                    scale = [size / base for size, base in zip(t["size"], unit)]
                    break
            shape = shapes[t["id"]]
            skill = next((ref for ref, recipe in state.get("available_skills", {}).items()
                          if recipe["shape"] == shape and recipe["operations"] == ["primitive.create", "object.transform"]), None)
            if skill:
                commands.append(command("skill.apply", skill=skill, part=t["id"], parameters=[
                    {"location": t["center"], "scale": scale, "rotation_deg": [0, 0, 0]}
                ]))
                continue
            commands.append(command("primitive.create", id=t["id"], shape=shape))
            commands.append(
                command(
                    "object.transform",
                    object=t["id"],
                    location=t["center"],
                    scale=scale,
                    rotation_deg=[0] * 3,
                )
            )
    elif faults or not state["detailed"]:
        stage = "repair" if faults else "detail"
        reason = "Correct " + ", ".join(sorted(faults))[:140] if faults else "Finish the exposed edges."
        for target in targets:
            key = target["id"]
            r = rows[key]
            if any(r.get("health", {}).values()):
                commands.append(command("mesh.clean", object=key))
                continue
            if deviations([dict(target, mirror_of=None)], [r]):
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
            elif key + "/symmetry" in faults and target["mirror_of"] in rows:
                # Align misplaced parts first. A later inspection can isolate residual shape errors.
                partner = next(t for t in targets if t["id"] == target["mirror_of"])
                if not deviations([dict(partner, mirror_of=None)], [rows[partner["id"]]]):
                    commands.append(command("mesh.fit_mirror", object=key, source=partner["id"]))
            elif (
                "asset/triangle_budget" in faults
                and not r["modified"]
                and r["kind"] == "MESH"
                and r["triangles"] > 12
            ):
                ratio = min(0.99, max(0.01, limit / sum(row["triangles"] for row in rows.values())))
                commands.append(command("modifier.decimate", object=key, ratio=ratio))
            if stage == "detail" and limit is None:
                if key not in original_ids and r["kind"] == "MESH" and not r["modified"]:
                    commands.append(command("modifier.bevel", object=key, width=0.015, segments=2))
        if stage == "detail" and not commands:
            # A read-only checkpoint can also trigger the optional Phase 04 review.
            reason = "Verify final dimensions and the triangle count."
            commands.append(command("object.measure", object=targets[0]["id"]))
    else:
        stage, reason = "finish", "Measured part bounds meet the dimensional brief."
    if stage == "repair" and not commands:
        if state["targets"]:
            raise PlanError(
                "needs_review", "No supported local repair for " + ", ".join(sorted(faults))[:140]
            )
        stage, reason = "detail", "Inspect unresolved features before requesting manual review."
        commands.append(command("object.measure", object=targets[0]["id"]))
    if state.get("last_error") and commands == state.get("last_commands"):
        raise PlanError("no_progress", "The available strategy already failed")
    parts = [t["id"] for t in targets]
    affected = sorted({
        c["args"]["part"] if c["tool"] == "skill.apply" else c["args"].get("object", c["args"].get("id"))
        for c in commands
    })
    steps = [] if stage == "finish" else [{"stage": stage, "parts": affected, "goal": reason}]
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
