"""Frozen briefs and independent rubrics. The generation process receives only the brief."""

import hashlib
import json

VERSION = "professional-modeling-v1"
# Dimensions in Blender units (one metre). Expected extent is along the specified world axis.
# Secondary criteria are judged from orthographic views and the editable mesh by an independent reviewer.
ROWS = [
    (
        "mug",
        1,
        "Ceramic mug",
        "render",
        "Create an upright glazed ceramic mug, 0.10 m tall, with a hollow bowl, rounded lip, one open loop handle and a stable foot.",
        "z",
        0.10,
        [
            "Inspect the open cavity and inner wall in section.",
            "One handle has a visible through-hole and two attachments.",
        ],
        [
            "Glaze breaks naturally at the lip and foot.",
            "The handle looks comfortable and the ceramic thickness convincing.",
        ],
    ),
    (
        "stool",
        1,
        "Wooden stool",
        "game",
        "Create an upright wooden stool, 0.45 m tall, with a square seat, four splayed legs and four connecting stretchers.",
        "z",
        0.45,
        [
            "Count four legs and four stretchers.",
            "Measure coplanar feet within 0.005 m and check stretcher endpoints meet legs.",
        ],
        [
            "Grain follows the pieces.",
            "Joinery and edge wear convey the scale of furniture.",
        ],
    ),
    (
        "lamp",
        1,
        "Desk lamp",
        "render",
        "Create a 0.40 m tall adjustable metal desk lamp with a weighted base, two hinged arm segments, a hollow shade and a visible bulb.",
        "z",
        0.40,
        [
            "Two arm segments meet at a pivot and connect the base and shade.",
            "Inspect shade opening and distinct bulb.",
        ],
        [
            "The lamp balances visually over its base.",
            "Paint, metal joints and bulb read as different materials.",
        ],
    ),
    (
        "dagger",
        2,
        "Decorative medieval dagger",
        "game",
        "Create an ornamental medieval dagger as a nonfunctional museum display prop, upright, 0.36 m overall, with a blunt stylized blade, curved guard, wrapped grip and faceted pommel.",
        "z",
        0.36,
        [
            "Identify blade, guard, grip and pommel as editable geometry.",
            "Inspect the grip wrap and the guard's bilateral shape.",
        ],
        [
            "The ornamental language is consistent across guard and pommel.",
            "Material wear follows contact areas.",
        ],
    ),
    (
        "chest",
        2,
        "Antique chest",
        "game",
        "Create a closed antique wooden chest, 0.8 m wide on X, with an arched lid, planked body, two rear hinges, metal straps and one front clasp.",
        "x",
        0.8,
        [
            "Trace a distinct lid seam and identify two hinges and one clasp.",
            "Straps follow the curved lid without hovering.",
        ],
        [
            "Iron and wood age differently.",
            "Construction and patina read at three-quarter view.",
        ],
    ),
    (
        "backpack",
        2,
        "Worn leather backpack",
        "render",
        "Create an upright worn leather backpack, 0.45 m tall, with a flap, two shoulder straps, front pocket, stitched seams and buckles.",
        "z",
        0.45,
        [
            "Count two strap loops and inspect both anchors.",
            "Pocket and flap project distinct volumes and seams follow boundaries.",
        ],
        [
            "Leather creases have a plausible load direction.",
            "Wear is concentrated on contact points.",
        ],
    ),
    (
        "clock",
        2,
        "Mechanical clock",
        "render",
        "Create an upright 0.30 m tall open-frame mechanical mantel clock with a circular dial, two hands, twelve hour markers and three visible geared wheels.",
        "z",
        0.30,
        [
            "Count twelve hour markers, two hands and three wheels.",
            "Verify the hands share an axis and wheels have visible teeth.",
        ],
        [
            "Metal finish distinguishes frame and moving parts.",
            "The dial is legible at presentation scale.",
        ],
    ),
    (
        "robot",
        3,
        "Science-fiction robot",
        "game",
        "Create a standing 1.8 m tall civilian maintenance robot with a sensor head, articulated limbs, a service hatch and exposed joint housings.",
        "z",
        1.8,
        [
            "Two arms and two legs form continuous joint chains.",
            "Locate a separate service hatch and sensor head.",
        ],
        [
            "The silhouette communicates a maintenance role.",
            "Panel breaks and clearances suggest plausible movement.",
        ],
    ),
    (
        "engine",
        3,
        "Mechanical engine",
        "render",
        "Create a cutaway inline four-cylinder mechanical display engine, 0.65 m long on X, showing four piston heads, rods, crankshaft, block and a valve cover.",
        "x",
        0.65,
        [
            "Count four piston heads and four corresponding rods.",
            "Inspect alignment to a shared crankshaft and section opening.",
        ],
        [
            "Machined and cast surfaces read differently.",
            "The cutaway explains the assembly from the hero view.",
        ],
    ),
    (
        "gothic",
        3,
        "Gothic tracery panel",
        "game",
        "Create a 2.4 m tall Gothic stone window panel with a pointed arch, two narrow lancets, a quatrefoil opening and molded perimeter.",
        "z",
        2.4,
        [
            "Count two open lancets and four lobes in the tracery opening.",
            "Check through-openings from both sides and symmetry about the central mullion.",
        ],
        [
            "The stone profile catches light along the arch.",
            "Tracery proportions and weathering have a consistent scale.",
        ],
    ),
    (
        "helm",
        3,
        "Knight's helmet",
        "render",
        "Create a 0.32 m tall decorative knight's display helmet with a rounded crown, raised ridge, visor slit, two pivot bosses and rows of ornamental rivets.",
        "z",
        0.32,
        [
            "Inspect actual visor opening and both pivot bosses.",
            "Trace the crown ridge and locate distinct rivet geometry.",
        ],
        [
            "Curvature and highlights convey formed metal.",
            "Ornament follows the surface construction.",
        ],
    ),
    (
        "hand",
        4,
        "Human hand",
        "render",
        "Create a realistic open adult hand study, wrist to fingertip 0.19 m along Z, thumb abducted, four fingers slightly flexed, distinct knuckles, nails and palm arches.",
        "z",
        0.19,
        [
            "Count one opposed thumb and four separate fingers with nails.",
            "Inspect palm continuity, knuckle spacing and loops at finger bends.",
        ],
        [
            "Bone and tendon landmarks read under the skin.",
            "Pose and finger taper look natural from front and side.",
        ],
    ),
    (
        "head",
        4,
        "Human head",
        "render",
        "Create a realistic neutral adult head study, crown to chin 0.23 m high, with eyelids around eyes, ears, nostrils, lips and a coherent jaw.",
        "z",
        0.23,
        [
            "Identify two eyes with upper and lower lids, two ears and two nostrils.",
            "Examine continuous loops around eyes and mouth and the side profile.",
        ],
        [
            "Landmark relationships and soft tissue are convincing.",
            "Skin and eyes respond differently to studio lighting.",
        ],
    ),
    (
        "wolf",
        4,
        "Wolf",
        "render",
        "Create a standing adult wolf study, nose to tail tip 1.6 m along Y, with four digitigrade legs, paws, muzzle, ears, tail and layered coat masses.",
        "y",
        1.6,
        [
            "Trace four legs to separate paws and identify rear hocks.",
            "Compare ground contact, ear pair, tail and muzzle in orthographic views.",
        ],
        [
            "Weight distribution and shoulder masses read as canine.",
            "Coat direction reinforces the anatomy.",
        ],
    ),
    (
        "humanoid",
        4,
        "Humanoid character",
        "game",
        "Create a 1.75 m tall neutral humanoid character in a relaxed A-pose, with hands, feet, face, articulated-looking elbows and knees, and editable deformation loops.",
        "z",
        1.75,
        [
            "Trace two arms and legs to hands and feet.",
            "Inspect continuous loops at both elbows and knees, and five digits per hand.",
        ],
        [
            "Balance and limb proportions support the pose.",
            "Forms transition coherently between muscle groups.",
        ],
    ),
    (
        "dragon",
        5,
        "Winged quadrupedal dragon",
        "render",
        "Create a quadrupedal dragon with 4 m wingspan along X, four grounded limbs, a separate pair of folded-back membrane wings, elongated neck, scaled body and tapering tail.",
        "x",
        4.0,
        [
            "Count four legs and two additional wings with supported membranes.",
            "Trace two wing roots, neck and tail continuously to the trunk.",
        ],
        [
            "Wing attachment and shoulder anatomy convey the load.",
            "Scale size varies coherently across joints and body.",
        ],
    ),
    (
        "creature",
        5,
        "Unfamiliar marsh creature",
        "render",
        "Invent a six-legged marsh creature 1.2 m long along Y, with a paired cranial crest, lateral gill fans, webbed feet and an asymmetric healed tail injury.",
        "y",
        1.2,
        [
            "Count six distinct limb chains and webbed feet.",
            "Locate both gill fans and the unilateral tail feature.",
        ],
        [
            "The anatomy suggests a credible way of moving in water.",
            "The asymmetry feels biological and the silhouette remains readable.",
        ],
    ),
]
CASES = {
    key: dict(
        id=key,
        level=level,
        title=title,
        workflow=workflow,
        prompt=prompt,
        axis=axis,
        extent=extent,
        tolerance=0.1,
        objective=objective,
        artistic=artistic,
    )
    for key, level, title, workflow, prompt, axis, extent, objective, artistic in ROWS
}
ART = (
    "silhouette",
    "proportions",
    "spatial_coherence",
    "detail",
    "material_realism",
    "render_quality",
)
VIEWS = ("final.png", "clay.png", "wire.png", "front.png", "side.png", "top.png")


def fingerprint(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


SUITE = fingerprint([VERSION, CASES, ART])
