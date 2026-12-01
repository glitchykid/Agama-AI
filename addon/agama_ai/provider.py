"""Offline test fixture and the minimal planning boundary."""

import json
import math
from typing import Protocol

from .contract import VERSION, PlanError

DEFAULT_PROMPT = "Create a decorative fantasy dagger"


class PlanningProvider(Protocol):
    def plan(self, prompt: str) -> bytes:
        """Return a versioned JSON plan. The consumer always validates the bytes."""
        ...


def ring_mesh(rings, sides, tip=None):
    """Build the fixture's faceted profiles around the local Z axis."""
    vertices = []
    faces = [list(reversed(range(sides)))]
    for row, (z, rx, ry) in enumerate(rings):
        for i in range(sides):
            angle = math.tau * i / sides
            vertices.append([round(rx * math.cos(angle), 6), round(ry * math.sin(angle), 6), z])
            if row:
                a = (row - 1) * sides + i
                b = (row - 1) * sides + (i + 1) % sides
                faces.append([a, b, b + sides, a + sides])
    last = len(vertices) - sides
    if tip is None:
        faces.append(list(range(last, last + sides)))
    else:
        apex = len(vertices)
        vertices.append([0, 0, tip])
        faces.extend([last + i, last + (i + 1) % sides, apex] for i in range(sides))
    return {"vertices": vertices, "faces": faces}


def crest_mesh():
    # A scalloped front silhouette for the ornamental crossguard.
    outline = [(-0.74, 0.28), (-0.48, 0.19), (-0.18, 0.26), (0, 0.33),
               (0.18, 0.26), (0.48, 0.19), (0.74, 0.28), (0.59, 0.02),
               (0.22, 0.03), (0, -0.10), (-0.22, 0.03), (-0.59, 0.02)]
    n = len(outline)
    vertices = [[x, y, z] for y in (-0.11, 0.11) for x, z in outline]
    faces = [list(reversed(range(n))), list(range(n, 2 * n))]
    for a in range(n):
        b = (a + 1) % n
        faces.append([a, b, n + b, n + a])
    return {"vertices": vertices, "faces": faces}


class DeterministicDemoProvider:
    """Every valid prompt returns the same decorative prop. No inference or I/O."""

    def plan(self, prompt: str) -> bytes:
        if type(prompt) is not str or len(prompt) > 512 or not prompt.strip():
            raise PlanError("invalid_prompt", "Enter a prompt of 1 to 512 characters")
        commands = []

        def add(tool, **args):
            commands.append({"tool": tool, "args": args})

        for key, color, metallic, roughness in (
            ("moonstone", [0.20, 0.49, 0.68], 0.62, 0.24),
            ("antique_gold", [0.57, 0.30, 0.075], 0.78, 0.32),
            ("indigo", [0.055, 0.035, 0.105], 0.12, 0.66),
            ("amethyst", [0.37, 0.12, 0.59], 0.38, 0.22),
        ):
            add("material.create", id=key, color=color, metallic=metallic, roughness=roughness)

        blade = ring_mesh([(0.12, 0.16, 0.075), (0.47, 0.28, 0.105),
                           (0.68, 0.20, 0.09), (1.63, 0.15, 0.07)], 4, tip=2.12)
        grip_rings = [(-0.98, 0.13, 0.12)]
        for i in range(6):
            z = -0.94 + i * 0.15
            grip_rings.extend([(z, 0.155, 0.13), (z + 0.045, 0.158, 0.134),
                               (z + 0.105, 0.135, 0.115)])
        grip_rings.append((0.055, 0.15, 0.13))
        pommel = ring_mesh([(-1.33, 0.045, 0.04), (-1.18, 0.21, 0.16),
                            (-1.09, 0.19, 0.15), (-0.94, 0.10, 0.095)], 8)
        parts = [("blade", blade, "moonstone"), ("guard", crest_mesh(), "antique_gold"),
                 ("grip", ring_mesh(grip_rings, 10), "indigo"), ("pommel", pommel, "amethyst")]
        for key, geometry, material in parts:
            add("mesh.create", id=key, **geometry)
            add("material.assign", object=key, material=material)
        add("modifier.bevel", object="guard", width=0.025, segments=2)
        return json.dumps({"version": VERSION, "commands": commands}, separators=(",", ":")).encode()
