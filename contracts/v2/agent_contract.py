# SPDX-License-Identifier: GPL-3.0-or-later
"""Agent decisions and compact observations. Vendored with the Blender extension."""

import math

if __package__ == "contracts.v2":
    from contracts.v1 import contract as wire
else:
    from . import contract as wire

MAX_PARTS = 12
MAX_BATCH = 32
MAX_ROUNDS = 8
MAX_TRIANGLES = 24000
MAX_SECONDS = 180
MAX_MESSAGE = 32 * 1024
STAGES = ("blockout", "detail", "repair", "finish")
positive_vec = wire.array(wire.number(0.001, 100), 3, 3)


def organic_nodes(rows):
    def node(row):
        wire.array(wire.number(-10, 10), 5, 5)(row)
        for radius in row[3:]:
            wire.number(0.005, 2)(radius)

    wire.array(node, 2, 8)(rows)
    axes = []
    for start, end in zip(rows, rows[1:]):
        axis = [b - a for a, b in zip(start[:3], end[:3])]
        length = math.hypot(*axis)
        wire.require(length >= 0.01, "Organic landmarks are too close")
        axes.append([v / length for v in axis])
    for a, b in zip(axes, axes[1:]):
        wire.require(sum(x * y for x, y in zip(a, b)) > -0.92, "Reversing organic path")


def organic_stroke(row):
    wire.array(wire.number(-1, 1), 4, 4)(row)
    wire.unit(row[0])
    wire.unit(row[1])
    wire.number(0.035, 0.5)(row[2])
    wire.number(-0.7, 0.8)(row[3])


TOOLS = {
    k: v
    for k, v in wire.TOOLS.items()
    if k
    in (
        "mesh.create",
        "primitive.create",
        "object.transform",
        "mesh.inset",
        "mesh.extrude",
        "modifier.bevel",
        "modifier.subdivision",
        "modifier.mirror",
    )
}
TOOLS.update(
    {
        "organic.loft": {
            "id": wire.identifier,
            "nodes": organic_nodes,
            "profile": wire.choice("round", "keel", "lens"),
            "strokes": wire.array(organic_stroke, 0, 8),
        },
        "curve.create": {
            "id": wire.identifier,
            "points": wire.array(wire.point, 2, 48),
            "radius": wire.number(0.001, 2),
        },
        "curve.set_point": {"object": wire.identifier, "index": wire.integer(0, 47), "position": wire.point},
        "mesh.offset_vertex": {
            "object": wire.identifier,
            "vertex": wire.integer(0, 2047),
            "offset": wire.point,
        },
        "mesh.clean": {"object": wire.identifier},
        "object.measure": {"object": wire.identifier},
        "mesh.fit_mirror": {"object": wire.identifier, "source": wire.identifier},
        "modifier.solidify": {"object": wire.identifier, "thickness": wire.number(0.001, 1)},
        "modifier.decimate": {"object": wire.identifier, "ratio": wire.number(0.01, 0.99)},
        "material.tint": {"object": wire.identifier, "color": wire.array(wire.unit, 3, 3)},
    }
)


def observations(rows):
    wire.require(type(rows) is list and len(rows) <= MAX_PARTS, "Too many observed parts")
    seen = set()
    for row in rows:
        wire.fields(
            row,
            (
                "id",
                "kind",
                "center",
                "size",
                "location",
                "rotation",
                "scale",
                "triangles",
                "modified",
                "base_vertices",
                "base_faces",
                "face_normals",
                "mirror_matches",
                *(("primitive_profile",) if type(row) is dict and "primitive_profile" in row else ()),
                *(
                    ("health", "contacts", "unchecked_contacts")
                    if type(row) is dict and "health" in row
                    else ()
                ),
            ),
        )
        key = row["id"]
        wire.identifier(key)
        wire.require(key not in seen, "Duplicate observed part")
        seen.add(key)
        wire.choice("MESH", "CURVE")(row["kind"])
        for name in ("center", "location", "rotation", "scale"):
            wire.array(wire.number(-10000, 10000), 3, 3)(row[name])
        wire.array(wire.number(0, 10000), 3, 3)(row["size"])
        wire.integer(1, MAX_TRIANGLES)(row["triangles"])
        wire.integer(1, 2048)(row["base_vertices"])
        wire.integer(0, 2048)(row["base_faces"])
        wire.array(wire.array(wire.number(-1.001, 1.001), 3, 3), 0, 6)(row["face_normals"])
        wire.require(len(row["face_normals"]) == min(6, row["base_faces"]), "Invalid base face sample")
        wire.require(type(row["modified"]) is bool, "Invalid modifier flag")
        wire.array(wire.identifier, 0, MAX_PARTS - 1)(row["mirror_matches"])
        if "health" in row:
            wire.fields(
                row["health"],
                ("loose_vertices", "degenerate_faces", "inconsistent_winding_edges", "non_manifold_interior"),
            )
            for count in row["health"].values():
                wire.integer(0, 100000)(count)
            for name in ("contacts", "unchecked_contacts"):
                wire.array(wire.identifier, 0, MAX_PARTS - 1)(row[name])
            wire.require(
                not set(row["contacts"]).intersection(row["unchecked_contacts"]),
                "Conflicting contact evidence",
            )
        if "primitive_profile" in row:
            wire.choice("cube", "cylinder", "other")(row["primitive_profile"])
    by_id = {row["id"]: row for row in rows}
    for row in rows:
        partners = row["mirror_matches"]
        for name in ("contacts", "unchecked_contacts"):
            contacts = row.get(name, [])
            wire.require(
                len(set(contacts)) == len(contacts) and set(contacts) <= seen - {row["id"]},
                "Invalid contact reference",
            )
            wire.require(
                all(row["id"] in by_id[k].get(name, []) for k in contacts), "Asymmetric contact report"
            )
        wire.require(
            set(partners) <= seen - {row["id"]} and len(partners) == len(set(partners)),
            "Invalid measured mirror partners",
        )
    wire.require(sum(r["triangles"] for r in rows) <= MAX_TRIANGLES, "Triangle budget exceeded")


def validate_targets(targets):
    wire.require(type(targets) is list and len(targets) <= MAX_PARTS, "Invalid part targets")
    ids = set()
    for row in targets:
        wire.fields(
            row,
            (
                "id",
                "size",
                "center",
                "mirror_of",
                *(("clear_of",) if type(row) is dict and "clear_of" in row else ()),
                *(("base_shape",) if type(row) is dict and "base_shape" in row else ()),
            ),
        )
        wire.identifier(row["id"])
        wire.require(row["id"] not in ids, "Duplicate target")
        ids.add(row["id"])
        positive_vec(row["size"])
        wire.point(row["center"])
        if row["mirror_of"] is not None:
            wire.identifier(row["mirror_of"])
        if "base_shape" in row:
            wire.choice("cube", "cylinder")(row["base_shape"])
    for row in targets:
        other = row["mirror_of"]
        wire.require(other is None or (other != row["id"] and other in ids), "Unknown symmetry partner")
        others = row.get("clear_of", [])
        wire.array(wire.identifier, 0, MAX_PARTS - 1)(others)
        wire.require(
            set(others) <= ids - {row["id"]} and len(others) == len(set(others)), "Invalid clearance partners"
        )


def validate_decision(value, observed):
    wire.fields(value, ("stage", "reason", "targets", "steps", "commands"))
    wire.choice(*STAGES)(value["stage"])
    wire.require(
        type(value["reason"]) is str and 0 < len(value["reason"].strip()) <= 240, "Invalid step reason"
    )
    validate_targets(value["targets"])
    observations(observed)
    commands = value["commands"]
    wire.require(type(commands) is list and len(commands) <= MAX_BATCH, "Invalid command batch")
    wire.require((not commands) == (value["stage"] == "finish"), "Only finish has an empty batch")
    steps = value["steps"]
    wire.require(
        type(steps) is list and len(steps) <= MAX_ROUNDS and bool(steps) == bool(commands),
        "Provide a bounded remaining work plan",
    )
    for step in steps:
        wire.fields(step, ("stage", "parts", "goal"))
        wire.choice("blockout", "detail", "repair")(step["stage"])
        wire.array(wire.identifier, 1, MAX_PARTS)(step["parts"])
        wire.require(len(set(step["parts"])) == len(step["parts"]), "Duplicate work-plan part")
        wire.require(type(step["goal"]) is str and 0 < len(step["goal"].strip()) <= 160, "Invalid step goal")
    wire.require(not steps or steps[0]["stage"] == value["stage"], "Execute the first planned stage")
    kinds = {r["id"]: r["kind"] for r in observed}
    modified = {r["id"] for r in observed if r["modified"]}
    for index, command in enumerate(commands):
        try:
            wire.fields(command, ("tool", "args"))
            tool, args = command["tool"], command["args"]
            wire.require(type(tool) is str and tool in TOOLS, "Unknown agent tool")
            schema = TOOLS[tool]
            wire.fields(args, schema)
            for name, check in schema.items():
                check(args[name])
            wire.require(
                args.get("object", args.get("id")) in steps[0]["parts"], "Command outside current step"
            )
            if "id" in args:
                key = args["id"]
                wire.require(
                    key not in kinds and len(kinds) < MAX_PARTS, "Duplicate ID or part budget exceeded"
                )
                kinds[key] = "CURVE" if tool == "curve.create" else "MESH"
                if tool == "mesh.create":
                    wire.validate_mesh(args)
                if tool == "curve.create":
                    points = args["points"]
                    wire.require(all(a != b for a, b in zip(points, points[1:])), "Duplicate curve points")
            else:
                key = args["object"]
                wire.require(key in kinds, "Unknown owned part", "unknown_reference")
                if tool.startswith(("mesh.", "modifier.")):
                    wire.require(kinds[key] == "MESH", "Expected a mesh part")
                if tool == "mesh.fit_mirror":
                    wire.require(
                        args["source"] != key and kinds.get(args["source"]) == "MESH", "Invalid mirror source"
                    )
                if tool == "curve.set_point":
                    wire.require(kinds[key] == "CURVE", "Expected a curve part")
                if tool.startswith("modifier."):
                    wire.require(key not in modified, "One modifier per part")
                    modified.add(key)
        except wire.PlanError as exc:
            exc.step = index
            raise


def check_scope(steps, targets):
    allowed = {t["id"] for t in targets}
    for step in steps:
        wire.require(set(step["parts"]) <= allowed, "Part outside the declared targets")


def deviations(targets, observed):
    """Compare evaluated world AABBs in Blender units. Symmetry is across world X=0."""
    by_id = {r["id"]: r for r in observed}
    issues = []
    for target in targets:
        key = target["id"]
        row = by_id.get(key)
        if row is None:
            issues.append(f"{key}: missing")
            continue
        size = row["size"]
        goal = target["size"]
        if any(abs(a - b) > max(0.005, 0.04 * b) for a, b in zip(size, goal)):
            issues.append(f"{key}: dimensions")
        ratios = [a / b for a, b in zip(size, goal)]
        if min(ratios) <= 0 or max(ratios) > 1.07 * min(ratios):
            issues.append(f"{key}: proportions")
        if any(abs(a - b) > 0.02 for a, b in zip(row["center"], target["center"])):
            issues.append(f"{key}: placement")
        other = by_id.get(target["mirror_of"])
        if other:
            reflected = [-other["center"][0], *other["center"][1:]]
            if (
                other["id"] not in row["mirror_matches"]
                or any(abs(a - b) > 0.02 for a, b in zip(row["center"], reflected))
                or any(abs(a - b) > 0.02 for a, b in zip(size, other["size"]))
            ):
                issues.append(f"{key}: symmetry")
    return issues
