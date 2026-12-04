# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-criterion residuals. Zero denotes a satisfied tolerance, not an artistic score."""

import itertools
import math

MAX_REPAIRS = 3
MIN_FRONT_IOU = 0.78
HEALTH = ("loose_vertices", "degenerate_faces", "inconsistent_winding_edges", "non_manifold_interior")


def primitive_profile(points, face_sizes):
    """Recognize the two base primitives supported by the dimensional brief."""
    if len(points) not in (8, 32):
        return "other"
    bounds = [(min(axis), max(axis)) for axis in zip(*points)]
    if any(hi - lo < 1e-8 for lo, hi in bounds):
        return "other"
    normalized = [
        tuple(round(2 * (c - lo) / (hi - lo) - 1, 4) for c, (lo, hi) in zip(v, bounds)) for v in points
    ]
    if len(points) == 8:
        corners = set(itertools.product((-1, 1), repeat=3))
        return "cube" if set(normalized) == corners and sorted(face_sizes) == [4] * 6 else "other"
    if sorted(face_sizes) != [4] * 16 + [16] * 2:
        return "other"
    rings = [{(x, y) for x, y, z in normalized if z == height} for height in (-1, 1)]
    if len(rings[0]) != 16 or rings[0] != rings[1]:
        return "other"
    angles = sorted(math.atan2(y, x) for x, y in rings[0])
    gaps = [b - a for a, b in zip(angles, angles[1:] + [angles[0] + 2 * math.pi])]
    regular = all(abs(g - math.tau / 16) < 0.001 for g in gaps)
    return "cylinder" if regular and all(abs(x * x + y * y - 1) < 0.001 for x, y in rings[0]) else "other"


def assess(targets, rows, triangle_budget=None):
    observed = {row["id"]: row for row in rows}
    defects = {}
    if triangle_budget is not None:
        excess = sum(r["triangles"] for r in rows) - triangle_budget
        if excess > 0:
            defects["asset/triangle_budget"] = excess

    def record(key, value):
        if value > 1e-6:
            defects[key] = round(value, 6)

    for t in targets:
        key = t["id"]
        row = observed.get(key)
        if row is None:
            defects[key + "/missing"] = 1
            continue
        if "base_shape" in t and row.get("primitive_profile") != t["base_shape"]:
            defects[key + "/base_shape"] = 1
        ratios = []
        for i, axis in enumerate("xyz"):
            actual, goal = row["size"][i], t["size"][i]
            record(f"{key}/size_{axis}", abs(actual - goal) / max(0.005, 0.04 * goal) - 1)
            record(f"{key}/center_{axis}", abs(row["center"][i] - t["center"][i]) / 0.02 - 1)
            ratios.append(actual / goal)
        record(key + "/proportions", max(ratios) / max(min(ratios), 1e-9) - 1.07)
        partner = t["mirror_of"]
        if partner in observed and partner not in row["mirror_matches"]:
            defects[key + "/symmetry"] = 1
        for metric, count in row.get("health", {}).items():
            record(key + "/" + metric, count)
    for a, b in itertools.combinations(targets, 2):
        x, y = a["id"], b["id"]
        if x not in observed or y not in observed:
            continue
        # A positive specified gap distinguishes separated components from designed joints.
        gap = max(
            abs(c - d) - (w + h) / 2 for c, d, w, h in zip(a["center"], b["center"], a["size"], b["size"])
        )
        if gap <= 0.02 and y not in a.get("clear_of", []) and x not in b.get("clear_of", []):
            continue
        for field in ("contacts", "unchecked_contacts"):
            if y in observed[x].get(field, []):
                defects["+".join(sorted((x, y))) + "/" + field] = 1
    return defects


def compare(before, after, before_ids, stage, visual_before, visual_after):
    worse = []
    for key, value in after.items():
        part, metric = key.split("/")
        if not before_ids and stage == "blockout" and key == "asset/triangle_budget":
            continue
        if part not in before_ids and metric.startswith(("size_", "center_", "proportions", "symmetry")):
            continue  # First measurable blockout of a previously missing part.
        if value > before.get(key, 0) + 1e-5:
            worse.append(key)
    for key, score in visual_before.items():
        if key not in visual_after or visual_after[key] < score - 1e-6:
            worse.append(key)
    if worse:
        return "Regression: " + ", ".join(sorted(worse))
    if stage == "repair":
        improved = any(after.get(k, 0) + 1e-5 < v for k, v in before.items())
        improved |= any(visual_after.get(k, 0) > v + 1e-6 for k, v in visual_before.items())
        if not improved:
            return "Repair produced no measured improvement"
    return None


def front_silhouette(raw, side=128):
    bg = raw[:3]
    mask = {
        (i % side, i // side)
        for i in range(side * side)
        if max(abs(raw[3 * i + k] - bg[k]) for k in range(3)) > 22
    }
    if not mask or sum(x in (0, side - 1) or y in (0, side - 1) for x, y in mask) > side // 2:
        return None
    xs, ys = zip(*mask)
    w, h = max(xs) - min(xs) + 1, max(ys) - min(ys) + 1
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2
    scale = max(w, h) / 48
    return {
        (x, y)
        for x in range(48)
        for y in range(48)
        if (round(cx + (x - 23.5) * scale), round(cy + (y - 23.5) * scale)) in mask
    }


def iou(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0
