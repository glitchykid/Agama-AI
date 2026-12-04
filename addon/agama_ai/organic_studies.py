# SPDX-License-Identifier: GPL-3.0-or-later
"""Original editable study guides, independent of the assembly engine."""

from copy import deepcopy


def part(
    key, nodes, parent=None, *, role="free", mirror=False, profile="round", strokes=()
):
    return dict(
        id=key,
        nodes=[list(n) for n in nodes],
        parent=list(parent) if parent else None,
        role=role,
        mirror=mirror,
        profile=profile,
        strokes=[list(s) for s in strokes],
    )


pod = part(
    "pod",
    [
        (0, 0, 0, 0.09, 0.09),
        (0, 0, 0.5, 0.35, 0.25),
        (0, 0, 1, 0.44, 0.32),
        (0, 0, 1.5, 0.22, 0.18),
        (0, 0, 2, 0.025, 0.025),
    ],
    strokes=[(0.57, 0.25, 0.11, 0.32)],
)
trunk = part(
    "trunk",
    [
        (0, -0.85, 1.25, 0.18, 0.25),
        (0, -0.45, 1.28, 0.34, 0.39),
        (0, 0.35, 1.36, 0.39, 0.47),
        (0, 0.75, 1.42, 0.24, 0.32),
    ],
)
hind = part(
    "hind",
    [
        (0.22, -0.56, 1.31, 0.21, 0.2),
        (0.26, -0.29, 0.80, 0.14, 0.13),
        (0.25, -0.68, 0.39, 0.085, 0.08),
        (0.25, -0.58, 0.09, 0.075, 0.1),
    ],
    ("trunk", 0),
    role="canine_hind",
    mirror=True,
    strokes=[(0.18, 0.25, 0.14, 0.5), (0.53, 0.7, 0.13, 0.38)],
)
runner = [
    trunk,
    hind,
    part(
        "front",
        [
            (0.26, 0.49, 1.4, 0.17, 0.17),
            (0.27, 0.33, 0.86, 0.11, 0.12),
            (0.26, 0.54, 0.25, 0.07, 0.065),
            (0.26, 0.61, 0.085, 0.085, 0.11),
        ],
        ("trunk", 2),
        mirror=True,
    ),
    part(
        "neck", [(0, 0.62, 1.47, 0.23, 0.25), (0, 0.91, 1.75, 0.19, 0.2)], ("trunk", 2)
    ),
    part(
        "muzzle",
        [
            (0, 0.84, 1.8, 0.19, 0.19),
            (0, 1.04, 1.86, 0.25, 0.23),
            (0, 1.4, 1.78, 0.13, 0.11),
        ],
        ("neck", 0),
    ),
    part(
        "ear",
        [(0.13, 1, 1.99, 0.09, 0.095), (0.18, 0.96, 2.24, 0.015, 0.012)],
        ("muzzle", 0),
        mirror=True,
    ),
    part(
        "tail",
        [
            (0, -0.76, 1.35, 0.13, 0.15),
            (0, -1.14, 1.22, 0.095, 0.085),
            (0, -1.52, 1.37, 0.025, 0.03),
        ],
        ("trunk", 0),
    ),
]
figure = [
    part(
        "torso",
        [
            (0, 0, 1.02, 0.24, 0.17),
            (0, 0, 1.25, 0.19, 0.14),
            (0, 0, 1.49, 0.285, 0.18),
            (0, 0, 1.62, 0.24, 0.13),
            (0, 0, 1.71, 0.078, 0.08),
        ],
        strokes=[(0.53, 0.25, 0.12, 0.22)],
    ),
    part(
        "face",
        [
            (0, 0.017, 1.70, 0.065, 0.07),
            (0, 0.02, 1.76, 0.11, 0.105),
            (0, 0, 1.88, 0.145, 0.135),
            (0, -0.016, 2.02, 0.09, 0.095),
        ],
        ("torso", 3),
        role="face",
        strokes=[
            (0.64, 0.17, 0.075, -0.35),
            (0.64, 0.33, 0.075, -0.35),
            (0.50, 0.25, 0.061, 0.80),
            (0.57, 0.25, 0.065, 0.28),
            (0.75, 0.23, 0.09, 0.18),
            (0.36, 0.14, 0.11, 0.24),
            (0.36, 0.36, 0.11, 0.24),
        ],
    ),
    part(
        "arm",
        [
            (0.24, 0, 1.55, 0.1, 0.105),
            (0.43, -0.015, 1.26, 0.072, 0.067),
            (0.52, 0.035, 0.99, 0.052, 0.046),
            (0.54, 0.061, 0.84, 0.061, 0.036),
        ],
        ("torso", 2),
        role="arm",
        mirror=True,
        strokes=[(0.18, 0.25, 0.14, 0.58), (0.50, 0.70, 0.12, 0.23)],
    ),
    part(
        "leg",
        [
            (0.135, 0, 1.07, 0.14, 0.15),
            (0.16, 0.047, 0.59, 0.091, 0.09),
            (0.16, -0.02, 0.13, 0.06, 0.064),
            (0.16, 0.17, 0.075, 0.083, 0.056),
        ],
        ("torso", 0),
        role="leg",
        mirror=True,
        strokes=[(0.18, 0.27, 0.16, 0.38), (0.55, 0.68, 0.12, 0.42)],
    ),
]
glider = [
    deepcopy(trunk),
    part(
        "crest",
        [
            (0.09, 0.59, 1.67, 0.095, 0.08),
            (0.17, 0.49, 1.96, 0.06, 0.05),
            (0.19, 0.37, 2.13, 0.01, 0.012),
        ],
        ("trunk", 2),
        profile="keel",
    ),
]
for name, y, tip in [("leading", 0.51, 1.02), ("trailing", 0.05, -0.71)]:
    glider.append(
        part(
            name,
            [
                (0.24, y, 1.46, 0.095, 0.08),
                (0.91, y * 1.25, 1.71, 0.059, 0.049),
                (1.72, tip, 1.58, 0.018, 0.018),
            ],
            ("trunk", 2),
            mirror=True,
            role="wing_ray",
        )
    )
glider += [
    part(
        "horn",
        [
            (0.12, 0.58, 1.62, 0.079, 0.08),
            (0.18, 0.66, 1.91, 0.045, 0.052),
            (0.21, 0.57, 2.12, 0.009, 0.01),
        ],
        ("trunk", 2),
        mirror=True,
        profile="keel",
    ),
    part(
        "claw",
        [
            (0.91, 0.64, 1.71, 0.061, 0.046),
            (0.98, 0.79, 1.67, 0.034, 0.038),
            (0.98, 0.84, 1.57, 0.008, 0.009),
        ],
        ("leading", 0),
        mirror=True,
        profile="keel",
    ),
]
for i in range(4):
    y = -0.54 + 0.20 * i
    glider.append(
        part(
            "scale_" + str(i),
            [
                (0.18, y + 0.18, 1.6, 0.10, 0.07),
                (0.21, y + 0.05, 1.65, 0.14, 0.085),
                (0.23, y - 0.13, 1.60, 0.018, 0.025),
            ],
            ("trunk", 1),
            mirror=True,
            profile="lens",
        )
    )


def blueprint(parts, ratios=(), webs=()):
    return dict(version=1, parts=parts, ratios=list(ratios), webs=list(webs))


STUDIES = {
    "pod": blueprint([pod]),
    "runner": blueprint(runner, [["hind", 0, 1, 1.02, 0.045]]),
    "figure": blueprint(
        figure, [["arm", 0, 1, 1.20, 0.055], ["leg", 0, 1, 1.04, 0.04]]
    ),
    "glider": blueprint(
        glider, webs=[dict(id="membrane", a="leading", b="trailing", mirror=True)]
    ),
}
