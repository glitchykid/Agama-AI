# SPDX-License-Identifier: GPL-3.0-or-later
"""Version 1 of the JSON tool contract. No Blender or third-party imports."""

import json
import math
import re
from collections import Counter

VERSION = 1
MAX_BYTES = 64 * 1024
MAX_JSON_DEPTH = 8
MAX_STEPS = 64
MAX_OBJECTS = 16
MAX_MATERIALS = 8
MAX_COLLECTIONS = 8
MAX_VERTICES = 256
MAX_FACES = 256
MAX_CORNERS = 16
ID = re.compile(r"[a-z][a-z0-9_]{0,31}", re.ASCII)


class PlanError(ValueError):
    def __init__(self, code, message, step=None):
        super().__init__(message)
        self.code = code
        self.step = step


def require(condition, message, code="invalid_parameter"):
    if not condition:
        raise PlanError(code, message)


def fields(value, expected):
    require(type(value) is dict and value.keys() == set(expected),
            "Expected exactly these fields: " + ", ".join(sorted(expected)))


def number(low, high):
    def check(value):
        require(type(value) in (float, int) and low <= value <= high and math.isfinite(value),
                f"Expected a finite number in [{low}, {high}]")
    return check


def integer(low, high):
    def check(value):
        require(type(value) is int and low <= value <= high, f"Expected integer in [{low}, {high}]")
    return check


def choice(*values):
    def check(value):
        require(type(value) is str and value in values, "Expected one of: " + ", ".join(values))
    return check


def array(check_item, low, high):
    def check(value):
        require(type(value) is list and low <= len(value) <= high, f"Expected {low}..{high} items")
        for item in value:
            check_item(item)
    return check


def identifier(value):
    require(type(value) is str and ID.fullmatch(value), "Expected a lowercase ASCII resource ID")


point = array(number(-100, 100), 3, 3)
index = integer(0, MAX_VERTICES - 1)
unit = number(0, 1)
length = number(0.0001, 10)
face_index = integer(0, 4095)

# The keys and validators here define the entire wire-level tool allowlist.
TOOLS = {
    "mesh.create": {"id": identifier, "vertices": array(point, 3, MAX_VERTICES),
                    "faces": array(array(index, 3, MAX_CORNERS), 1, MAX_FACES)},
    "primitive.create": {"id": identifier, "shape": choice("cube", "cylinder")},
    "object.transform": {"object": identifier, "location": point,
                         "rotation_deg": array(number(-360, 360), 3, 3),
                         "scale": array(number(0.001, 100), 3, 3)},
    "mesh.extrude": {"object": identifier, "face": face_index, "distance": length},
    "mesh.inset": {"object": identifier, "face": face_index, "thickness": length},
    "modifier.bevel": {"object": identifier, "width": length, "segments": integer(1, 3)},
    "modifier.mirror": {"object": identifier, "axis": choice("X", "Y", "Z")},
    "modifier.subdivision": {"object": identifier, "levels": integer(1, 2)},
    "material.create": {"id": identifier, "color": array(unit, 3, 3), "metallic": unit,
                        "roughness": unit},
    "material.assign": {"object": identifier, "material": identifier},
    "collection.create": {"id": identifier},
    "object.collect": {"object": identifier, "collection": identifier},
    "object.inspect": {"object": identifier},
}
CREATES = {"mesh.create": "object", "primitive.create": "object", "material.create": "material",
           "collection.create": "collection"}
LIMITS = {"object": MAX_OBJECTS, "material": MAX_MATERIALS, "collection": MAX_COLLECTIONS}


def validate_mesh(args):
    vertices = args["vertices"]
    faces = args["faces"]
    seen = set()
    for face in faces:
        require(max(face) < len(vertices), "Face references a missing vertex")
        key = frozenset(face)
        require(len(key) == len(face) and key not in seen, "Repeated vertex or duplicate face")
        # Newell's vector has magnitude twice the polygon area for a planar face.
        area = [0.0, 0.0, 0.0]
        for i, index_a in enumerate(face):
            a, b = vertices[index_a], vertices[face[(i + 1) % len(face)]]
            require(a != b, "Coincident adjacent face vertices")
            for axis in range(3):
                j, k = (axis + 1) % 3, (axis + 2) % 3
                area[axis] += (a[j] - b[j]) * (a[k] + b[k])
        require(math.hypot(*area) > 2e-12, "Degenerate face area")
        seen.add(key)


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "Duplicate JSON key", "invalid_json")
        result[key] = value
    return result


def reject_constant(_value):
    raise PlanError("invalid_json", "Non-finite JSON constant")


def check_depth(payload):
    """Bound nesting before allocating JSON containers, independent of interpreter limits."""
    depth = 0
    in_string = False
    escaped = False
    for byte in payload:
        if in_string:
            if escaped:
                escaped = False
            elif byte == ord("\\"):
                escaped = True
            elif byte == ord('"'):
                in_string = False
        elif byte == ord('"'):
            in_string = True
        elif byte in b"[{":
            depth += 1
            require(depth <= MAX_JSON_DEPTH, "JSON nesting exceeds 8 containers", "invalid_json")
        elif byte in b"]}":
            depth -= 1
            require(depth >= 0, "Unexpected closing JSON delimiter", "invalid_json")


def decode_json(payload):
    """Decode bounded transport data after the caller enforces its endpoint byte limit."""
    check_depth(payload)
    try:
        return json.loads(payload.decode("utf-8"), object_pairs_hook=unique_keys,
                          parse_constant=reject_constant)
    except PlanError:
        raise
    except (ValueError, RecursionError) as exc:
        raise PlanError("invalid_json", "Malformed or excessively nested UTF-8 JSON") from exc


def parse_plan(payload):
    """Accept only a bounded UTF-8 byte stream. Validate all references before execution."""
    require(type(payload) is bytes and 0 < len(payload) <= MAX_BYTES,
            "Expected 1..65536 bytes of UTF-8 JSON", "payload_limit")
    plan = decode_json(payload)
    fields(plan, ("version", "commands"))
    require(type(plan["version"]) is int and plan["version"] == VERSION,
            "Unsupported command format version", "unsupported_version")
    commands = plan["commands"]
    require(type(commands) is list and 1 <= len(commands) <= MAX_STEPS,
            "Expected 1..64 tool commands", "step_limit")
    resources = {}
    counts = Counter()
    modified = set()
    for i, command in enumerate(commands):
        try:
            fields(command, ("tool", "args"))
            tool = command["tool"]
            require(type(tool) is str and tool in TOOLS, "Unknown tool", "unknown_tool")
            args = command["args"]
            schema = TOOLS[tool]
            fields(args, schema)
            for name, check in schema.items():
                try:
                    check(args[name])
                except PlanError as exc:
                    raise PlanError(exc.code, f"{name}: {exc}") from exc
            for kind in ("object", "material", "collection"):
                if kind in args:
                    require(resources.get(args[kind]) == kind, f"Unknown job {kind}: {args[kind]}",
                            "unknown_reference")
            if tool in CREATES:
                key, kind = args["id"], CREATES[tool]
                require(key not in resources, "Duplicate resource ID", "duplicate_id")
                resources[key] = kind
                counts[kind] += 1
                require(counts[kind] <= LIMITS[kind], f"Too many {kind} resources", "resource_limit")
            if tool == "mesh.create":
                validate_mesh(args)
            if tool.startswith("modifier."):
                key = args["object"]
                require(key not in modified, "At most one live modifier per object", "resource_limit")
                modified.add(key)
        except PlanError as exc:
            exc.step = i
            raise
    return commands
