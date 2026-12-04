# SPDX-License-Identifier: GPL-3.0-or-later
"""Bounded anatomical guides. All coordinates are rest-space Blender units."""

import math

from . import agent_contract as ac
from . import contract as wire

LANDMARKS = {
    "free": (),
    "arm": ("shoulder", "elbow", "wrist", "hand"),
    "leg": ("hip", "knee", "ankle", "foot"),
    "canine_hind": ("hip", "stifle", "hock", "paw"),
    "wing_ray": ("wrist", "knuckle", "tip"),
    "face": ("chin", "jaw", "cheek", "crown"),
}


# Localized surface volumes in a neutral guide frame. These are artist-editable
# approximations of external muscle masses, expressed in normalized coordinates.
MUSCLE_FIELDS = {
    "arm": {
        "upper_arm_flexors": (0.17, 0.25, 0.12, 0.22),
        "forearm_extensors": (0.46, 0.71, 0.10, 0.13),
    },
    "leg": {"quadriceps": (0.17, 0.25, 0.15, 0.24), "calf": (0.49, 0.74, 0.13, 0.19)},
    "canine_hind": {
        "thigh": (0.16, 0.22, 0.14, 0.21),
        "gastrocnemius": (0.48, 0.68, 0.12, 0.18),
    },
}


def variants(part):
    yield part["id"], False
    if part["mirror"]:
        yield part["id"] + "_m", True


def validate(design):
    wire.fields(design, ("version", "parts", "webs", "ratios"))
    wire.integer(1, 1)(design["version"])
    parts = {}
    names = set()
    bones = 0

    def reserve(item):
        wire.identifier(item["id"])
        wire.require(type(item["mirror"]) is bool, "Expected mirror flag")
        for name, _ in variants(item):
            wire.require(name not in names, "Duplicate organic part")
            names.add(name)

    def part(item):
        nonlocal bones
        wire.fields(
            item, ("id", "nodes", "profile", "strokes", "role", "parent", "mirror")
        )
        for key, check in ac.TOOLS["organic.loft"].items():
            check(item[key])
        reserve(item)
        role = item["role"]
        wire.choice(*LANDMARKS)(role)
        nodes = item["nodes"]
        wire.require(
            not LANDMARKS[role] or len(nodes) == len(LANDMARKS[role]),
            "Missing anatomical landmark",
        )
        parent = item["parent"]
        if parent is None:
            wire.require(not parts and not item["mirror"], "Expected one central root")
        else:
            wire.require(
                type(parent) is list and len(parent) == 2,
                "Expected parent [part, segment]",
            )
            wire.identifier(parent[0])
            wire.require(parent[0] in parts, "Parent must precede child")
            wire.integer(0, len(parts[parent[0]]["nodes"]) - 2)(parent[1])
        bones += (len(nodes) - 1) * (1 + item["mirror"])
        parts[item["id"]] = item

    wire.array(part, 1, 32)(design["parts"])

    def web(item):
        wire.fields(item, ("id", "a", "b", "mirror"))
        reserve(item)
        for name in ("a", "b"):
            wire.identifier(item[name])
            wire.require(item[name] in parts, "Unknown membrane rail")
        a, b = (parts[item[k]] for k in ("a", "b"))
        wire.require(len(a["nodes"]) == len(b["nodes"]), "Incompatible membrane rails")
        wire.require(
            not item["mirror"] or a["mirror"] and b["mirror"], "Missing mirrored rail"
        )
        wire.require(
            all(
                math.dist(x[:3], y[:3]) > 0.025 for x, y in zip(a["nodes"], b["nodes"])
            ),
            "Overlapping membrane rails",
        )

    wire.array(web, 0, 8)(design["webs"])
    wire.require(len(names) <= 48 and bones <= 96, "Organic assembly budget exceeded")

    def ratio(row):
        wire.require(
            type(row) is list and len(row) == 5, "Expected segment ratio constraint"
        )
        key, a, b, target, tolerance = row
        wire.identifier(key)
        wire.require(key in parts, "Unknown ratio part")
        nodes = parts[key]["nodes"]
        for index in (a, b):
            wire.integer(0, len(nodes) - 2)(index)
        wire.number(0.05, 20)(target)
        wire.number(0.001, 0.5)(tolerance)

        def length(i):
            return math.dist(nodes[i][:3], nodes[i + 1][:3])

        wire.require(
            abs(length(a) / length(b) - target) <= tolerance,
            "Segment proportion outside design tolerance",
        )

    wire.array(ratio, 0, 24)(design["ratios"])
