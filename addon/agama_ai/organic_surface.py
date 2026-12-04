# SPDX-License-Identifier: GPL-3.0-or-later
"""Original normalized base cages, swept profiles and bounded additive sculpt fields."""

import json
import math
from functools import lru_cache

from mathutils import Vector
from mathutils.bvhtree import BVHTree

from .contract import require


@lru_cache(maxsize=96)
def base_mesh(profile, sides, rings):
    """Return a reusable closed unit cage; Z is the longitudinal coordinate."""
    require(
        profile in ("round", "keel", "lens") and 6 <= sides <= 32 and 2 <= rings <= 81,
        "Invalid organic base cage",
    )
    verts = []
    for row in range(rings):
        for col in range(sides):
            a = math.tau * col / sides
            x, y = math.cos(a), math.sin(a)
            if profile == "keel":
                y *= 0.65 + 0.35 * abs(y) ** 4
            elif profile == "lens":
                y *= 0.42 * (1 - 0.45 * abs(x))
            verts.append((x, y, row / (rings - 1)))
    bottom = len(verts)
    verts.extend([(0, 0, 0), (0, 0, 1)])
    faces = []
    for col in range(sides):
        nxt = (col + 1) % sides
        faces.append((bottom, nxt, col))
        for row in range(rings - 1):
            a, b = row * sides + col, row * sides + nxt
            faces.append((a, b, b + sides, a + sides))
        last = (rings - 1) * sides
        faces.append((bottom + 1, last + col, last + nxt))
    return tuple(verts), tuple(faces)


def frames(nodes):
    points = [Vector(row[:3]) for row in nodes]
    axes = [(b - a).normalized() for a, b in zip(points, points[1:])]
    require(all(a.length > 0.99 for a in axes), "Coincident organic landmarks")
    require(
        all(a.dot(b) > -0.92 for a, b in zip(axes, axes[1:])), "Reversing organic path"
    )
    tangents = [
        axes[0],
        *((a + b).normalized() for a, b in zip(axes, axes[1:])),
        axes[-1],
    ]
    normal = Vector((1, 0, 0)) if abs(tangents[0].x) < 0.9 else Vector((0, 1, 0))
    normals = []
    previous = tangents[0]
    for tangent in tangents:
        normal = previous.rotation_difference(tangent) @ normal
        normal = (normal - tangent * normal.dot(tangent)).normalized()
        normals.append(normal)
        previous = tangent
    return points, tangents, normals


def loft(nodes, profile, strokes, sides, steps):
    points, tangents, normals = frames(nodes)
    count = len(nodes) - 1
    rings = count * steps + 1
    unit, faces = base_mesh(profile, sides, rings)
    vertices, centers, stations = [], [], []
    for row in range(rings):
        i = min(row // steps, count - 1)
        t = row / steps - i
        center = points[i].lerp(points[i + 1], t)
        tangent = tangents[i].lerp(tangents[i + 1], t).normalized()
        u = normals[i].lerp(normals[i + 1], t)
        u = (u - tangent * u.dot(tangent)).normalized()
        v = tangent.cross(u)
        blend = t * t * (3 - 2 * t)
        rx, ry = [(1 - blend) * nodes[i][k] + blend * nodes[i + 1][k] for k in (3, 4)]
        for col in range(sides):
            x, y, z = unit[row * sides + col]
            gain = 1.0
            for at, turn, spread, amount in strokes:
                delta = (col / sides - turn + 0.5) % 1 - 0.5
                gain += amount * math.exp(
                    -0.5 * (((z - at) / spread) ** 2 + (delta / spread) ** 2)
                )
            radial = (u * x * rx + v * y * ry) * max(0.2, min(2.5, gain))
            vertices.append(center + radial)
            centers.append(center)
            stations.append(row / steps)
    for idx in (0, -1):
        direction = -1 if idx == 0 else 1
        vertices.append(
            points[idx] + direction * tangents[idx] * min(nodes[idx][3:]) * 0.4
        )
        centers.append(points[idx])
        stations.append(0 if idx == 0 else count)
    return vertices, faces, centers, stations


def retopology(source_vertices, source_faces, nodes, profile, sides=12, steps=3):
    """Project an organized deformation cage onto a radial sculpt in rest space."""
    tree = BVHTree.FromPolygons(source_vertices, source_faces)
    cage, faces, origins, stations = loft(nodes, profile, [], sides, steps)
    result = []
    for vertex, origin in zip(cage, origins):
        direction = vertex - origin
        hit, _, _, _ = tree.ray_cast(origin, direction.normalized(), 30.0)
        require(
            hit is not None and (hit - origin).dot(direction) > 0,
            "Sculpt projection missed the source",
        )
        result.append(hit)
    return result, faces, stations


def loft_command(job, id, nodes, profile, strokes):
    from .modeling import mesh_create

    verts, faces, _, _ = loft(nodes, profile, strokes, 12, 3)
    mesh_create(job, id, verts, faces)
    job.objects[id]["organic_agent_guide"] = json.dumps(
        dict(id=id, nodes=nodes, profile=profile, strokes=strokes)
    )
    for face in job.objects[id].data.polygons:
        face.use_smooth = True
