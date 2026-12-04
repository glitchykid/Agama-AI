"""Technical acceptance checks for a static mesh in metres and a single texture atlas."""

import math
from collections import defaultdict


def triangle_area(points):
    a, b, c = points
    return abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])) * 0.5


def interior_overlap(a, b):
    # Separating axes for convex triangles. Touching edges have zero intersection area.
    for tri in (a, b):
        for p, q in zip(tri, tri[1:] + tri[:1]):
            nx, ny = p[1] - q[1], q[0] - p[0]
            x = [u * nx + v * ny for u, v in a]
            y = [u * nx + v * ny for u, v in b]
            if min(max(x), max(y)) - max(min(x), min(y)) <= 1e-9 * math.hypot(nx, ny):
                return False
    return True


def atlas_metrics(triangles, areas, side, min_density, stack_groups=None):
    """Only test faces sampling the same baked image. Each LOD owns a distinct atlas."""
    if not triangles or len(triangles) != len(areas):
        raise ValueError("Missing UV triangles")
    grid = defaultdict(list)
    densities = []
    overlaps = allowed = invalid = pairs = 0
    usage = 0.0
    for i, (uv, world_area) in enumerate(zip(triangles, areas)):
        if not (
            math.isfinite(world_area)
            and world_area > 1e-14
            and all(math.isfinite(c) and -1e-6 <= c <= 1.000001 for p in uv for c in p)
        ):
            invalid += 1
            continue
        area = triangle_area(uv)
        if area < 1e-12:
            invalid += 1
            continue
        densities.append(side * math.sqrt(area / world_area))
        axes = [range(max(0, int(min(v) * 32)), min(31, int(max(v) * 32)) + 1) for v in zip(*uv)]
        cells = [(x, y) for x in axes[0] for y in axes[1]]
        other = {j for cell in cells for j in grid[cell]}
        pairs += len(other)
        if pairs > 2_000_000:
            raise ValueError("UV intersection work limit exceeded")
        repeated = False
        for j in other:
            if interior_overlap(uv, triangles[j]):
                if (
                    stack_groups
                    and stack_groups[i] > 0
                    and stack_groups[i] == stack_groups[j]
                    and sorted(uv) == sorted(triangles[j])
                ):
                    allowed += 1
                    repeated = True
                else:
                    overlaps += 1
        if not repeated:
            usage += area
        for cell in cells:
            grid[cell].append(i)
    return {
        "invalid_uv_triangles": invalid,
        "overlapping_pairs": overlaps,
        "approved_stacks": allowed,
        "coverage": usage,
        "min_px_per_m": min(densities, default=0),
        "max_px_per_m": max(densities, default=0),
        "below_density": sum(d + 1e-4 < min_density for d in densities),
    }


def require_atlas(metrics):
    failures = {
        k: metrics[k] for k in ("invalid_uv_triangles", "overlapping_pairs", "below_density") if metrics[k]
    }
    if failures:
        raise ValueError(f"Atlas does not meet requirements: {failures}")


def triangle_limits(weights, budget):
    """Allocate a shared cap proportionally while preserving a minimum per component."""
    floors = [min(12, n) for n in weights]
    if sum(floors) > budget:
        floors = [min(4, n) for n in weights]
    if sum(floors) > budget:
        raise ValueError("Triangle budget cannot retain all components")
    if sum(weights) <= budget:
        return list(weights)
    remaining = budget - sum(floors)
    extra = [n - f for n, f in zip(weights, floors)]
    scaled = [remaining * n / sum(extra) for n in extra]
    allocations = [f + int(n) for f, n in zip(floors, scaled)]
    order = sorted(range(len(weights)), key=lambda i: scaled[i] % 1, reverse=True)
    for i in order[: budget - sum(allocations)]:
        allocations[i] += 1
    return allocations
