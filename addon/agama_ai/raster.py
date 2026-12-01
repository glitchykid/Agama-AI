"""Orthographic diagnostic rasterizer for the private Python worker."""

import base64
import time

import numpy as np

SIDE = 128
BACKGROUND = 24


def rgb_frame(pixels):
    return base64.b64encode(np.ascontiguousarray(pixels, dtype=np.uint8).tobytes()).decode("ascii")


def project(tris, colors, direction, material, deadline):
    eye = np.array(direction, dtype=float)
    eye /= np.linalg.norm(eye)
    right = np.cross([0, 0, 1], eye)
    right /= np.linalg.norm(right)
    up = np.cross(eye, right)
    camera = tris @ np.array([right, -up, eye]).T
    xy = camera[:, :, :2]
    low, high = xy.min(axis=(0, 1)), xy.max(axis=(0, 1))
    xy[:] = (xy - (low + high) / 2) * ((SIDE - 12) / max(1e-8, max(high - low))) + SIDE / 2
    normals = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    light = np.array([-0.36, -0.48, 0.8])
    shade = 0.36 + 0.64 * abs(normals @ light) / np.maximum(np.linalg.norm(normals, axis=1), 1e-12)
    rgb = np.clip(colors[:, :3], 0, 1) if material else np.full((len(tris), 3), 0.72)
    radiance = rgb * shade[:, None]
    if material:
        half = light + eye
        half /= np.linalg.norm(half)
        cosine = abs(normals @ half) / np.maximum(np.linalg.norm(normals, axis=1), 1e-12)
        metallic, roughness = colors[:, 3:4], colors[:, 4:5]
        highlight = np.clip(cosine[:, None], 0, 1) ** (2 + 62 * (1 - roughness))
        radiance = radiance * (1 - 0.5 * metallic) + highlight * (0.04 + metallic * rgb)
    paint = np.clip(radiance, 0, 1) ** (1 / 2.2) * 255
    canvas = np.full((SIDE, SIDE, 3), BACKGROUND, np.uint8)
    wire = canvas.copy()
    depth = np.full((SIDE, SIDE), -np.inf)
    for i, triangle in enumerate(camera):
        if i % 64 == 0:
            if time.monotonic() >= deadline:
                raise ValueError("Diagnostic render deadline exceeded")
        (ax, ay, az), (bx, by, bz), (cx, cy, cz) = triangle
        area = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(area) < 1e-8:
            continue
        x0, y0 = np.floor(xy[i].min(axis=0)).astype(int)
        x1, y1 = np.ceil(xy[i].max(axis=0)).astype(int) + 1
        yy, xx = np.ogrid[y0:y1, x0:x1]
        a = ((by - cy) * (xx + 0.5 - cx) + (cx - bx) * (yy + 0.5 - cy)) / area
        b = ((cy - ay) * (xx + 0.5 - cx) + (ax - cx) * (yy + 0.5 - cy)) / area
        c = 1 - a - b
        z = a * az + b * bz + c * cz
        buffer = depth[y0:y1, x0:x1]
        visible = (np.minimum(np.minimum(a, b), c) >= 0) & (z > buffer)
        buffer[visible] = z[visible]
        canvas[y0:y1, x0:x1][visible] = paint[i]
        if material:
            edges = np.zeros_like(visible)
            for weight, p, q in ((a, 1, 2), (b, 0, 2), (c, 0, 1)):
                edges |= weight * abs(area) <= 0.85 * np.linalg.norm(xy[i, p] - xy[i, q])
            wire[y0:y1, x0:x1][visible] = np.where(edges[visible, None], 225, 58)
    return rgb_frame(canvas), rgb_frame(wire)


def unpack(snapshot):
    packet = np.frombuffer(base64.b64decode(snapshot, validate=True), dtype="<f4").reshape(-1, 14)
    if not 0 < len(packet) <= 4000 or not np.isfinite(packet).all():
        raise ValueError("Invalid diagnostic mesh")
    triangles = packet[:, :9].reshape(-1, 3, 3).astype(float)
    colors = packet[:, 9:]
    return triangles, colors


def render(snapshot):
    triangles, colors = unpack(snapshot)
    deadline = time.monotonic() + 4
    front, _ = project(triangles, colors, (0, -1, 0), False, deadline)
    side, _ = project(triangles, colors, (1, 0, 0), False, deadline)
    material, wire = project(triangles, colors, (1, -2, 1), True, deadline)
    return {"front_clay": front, "side_clay": side, "material": material, "wire": wire}
