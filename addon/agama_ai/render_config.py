"""Presentation settings shared by the panel, saved presets and the offline worker."""

import re

STYLES = ("STUDIO", "PRODUCT", "CINEMATIC")
ENGINES = ("CYCLES", "BLENDER_EEVEE_NEXT")
RANGES = {
    "width": (64, 2048),
    "height": (64, 2048),
    "samples": (1, 128),
    "frames": (1, 96),
    "detail": (0, 3),
    "subdivision": (0, 2),
    "seconds": (30, 1800),
    "micro": (0.0, 1.0),
    "fstop": (0.0, 32.0),
    "power": (0.1, 4.0),
}
FINISHES = ("SOURCE", "WALNUT", "BRASS", "GLAZE")
PRESET_KEYS = (*RANGES, "style", "engine", "finish")


def validate(options):
    if type(options) is not dict or set(options) != set(PRESET_KEYS):
        raise ValueError("Unexpected presentation settings")
    if options["style"] not in STYLES or options["engine"] not in ENGINES:
        raise ValueError("Unknown render style or engine")
    if options["finish"] not in FINISHES:
        raise ValueError("Unknown surface finish")
    for key, (low, high) in RANGES.items():
        value = options[key]
        types = (int,) if type(low) is int else (float, int)
        if type(value) not in types or not low <= value <= high:
            raise ValueError(f"Invalid {key}")
    if (
        options["width"] * options["height"] * options["frames"] * options["samples"]
        > 300_000_000
    ):
        raise ValueError(
            "Reduce resolution, frames or samples to fit the render budget"
        )


def radiance_size(data):
    """Read the bounded header before handing an HDRI to Blender's image decoder."""
    if not 0 < len(data) <= 32 * 1024**2:
        raise ValueError("HDRI file exceeds the 32 MiB limit")
    header = data[:8192].replace(b"\r\n", b"\n")
    match = re.match(
        rb"^#\?(?:RADIANCE|RGBE)\n[^\x00]*?\n\n-Y (\d{1,5}) \+X (\d{1,5})\n", header
    )
    if not match or b"FORMAT=32-bit_rle_rgbe\n" not in match[0]:
        raise ValueError("Choose a standard -Y +X Radiance RGBE (.hdr) environment")
    h, w = map(int, match.groups())
    if w != h * 2 or not 1 <= h <= 2048:
        raise ValueError("Choose a 2:1 panorama up to 4096 by 2048")
    return w, h


def penalties(metrics):
    """Dimensionless shortfalls in subject framing, exposure and tonal separation."""
    return (
        abs(metrics["extent"] - 0.77)
        + metrics["offset"]
        + 2 * metrics["touches_border"],
        max(0.0, 0.16 - metrics["median"], metrics["median"] - 0.62)
        + metrics["clipped"],
        max(0.0, 0.14 - metrics["contrast"]),
    )


def improved(before, after):
    old, new = penalties(before), penalties(after)
    return all(b <= a + 0.006 for a, b in zip(old, new)) and sum(old) - sum(new) > 0.015
