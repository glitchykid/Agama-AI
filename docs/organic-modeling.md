# Organic Modeling · experimental

Build an editable organic model from a chain of cross sections, pose it, and measure how its surface deforms. A plant pod, a running quadruped, a humanoid and a fictional glider provide independent starting points. The same tools accept a new body plan with any set of named parts.

## Build, edit and pose

1. Install the extension ZIP from the [build instructions](../README.md#build-and-install). In the 3D Viewport, open **N → Agama AI → Organic Modeling** in Object Mode.
2. Choose a **Starting guide** and click **Build rigged model**. A new **Agama Organic** collection appears at the guide coordinates. **Guide text**, when set, takes priority over the starting guide. Clear it to switch back to the menu choice.
3. For a custom design click **New editable guide**. Open the resulting JSON in Blender's Text Editor. Edit the landmarks, radius, strokes, attachments, ratios or membranes. Build again to compare two independent versions. Hide the older collection if the models overlap.
4. Select the armature in the Outliner, enter Pose Mode and rotate a segment. **Check current deformation** reports the minimum and maximum edge-length ratios relative to the base mesh and names parts outside the study limits. It also flags collapsed polygons. A restorable neutral pose and a range of representative poses matter more than a single maximum.
5. To edit a surface, reveal its **sculpt** mesh in the Outliner and edit the vertices in rest space. Hide it again, select its matching **cage** in Object Mode and choose **Project sculpt onto selected cage**. The resulting shape key has a slider. Set other projected keys to zero before projecting another variant. Save your scene normally.

The local mode has no network or model dependency. In Autonomous AI the planner can submit the v2 tool `organic.loft` and inspect the resulting mesh through the existing checkpoint loop. Select loft objects from one task, make the intended root active and click **Guide from selected agent lofts**. This reads their original creation parameters and current translation and uniform positive scale. Later mesh edits, modifiers and rotated frames need manual interpretation. Review the proposed nearest-segment attachments before building the rig. The four supplied guides are authored studies. The installed-package acceptance test also submits a separate tendril through the agent execution engine and builds its rig through the panel operators.

## Guide format v1

The guide contains `version`, `parts`, `webs` and `ratios`. Each part has an independent lowercase ID, a semantic role, ordered nodes, a profile, sculpt strokes, an attachment and an optional mirror across X = 0. All dimensions use Blender units in rest space. A minimal custom guide is:

```json
{
  "version": 1,
  "parts": [{
    "id": "reed", "role": "free", "profile": "lens", "parent": null, "mirror": false,
    "nodes": [[0,0,0,0.12,0.10],[0.04,0,0.65,0.22,0.07],[0.17,0,1.2,0.02,0.02]],
    "strokes": [[0.5,0.25,0.10,0.28]]
  }],
  "webs": [],
  "ratios": []
}
```

- Each node gives center XYZ and two radii. Two to eight distinct nodes define a path. Its transported frame controls section orientation. The three original reusable indexed base meshes have round, keeled and flattened lens profiles. Their ring counts adapt to the guide.
- Each stroke specifies longitudinal fraction, angular turn, spread and signed radial gain. Positive strokes build muscle, cheek or brow volume. Negative strokes carve depressions. Limb roles also provide named external muscle fields. Explicit strokes can accentuate or counter them.
- Attach a part with `"parent":["torso",1]` to segment 1 of an earlier part. The first part is the single root. Roles provide landmark order for arms, legs, canine hindlimbs, faces and wing rays. Use `free` for other structures. Mirroring reflects geometry, reverses polygon winding and duplicates the bone chain and bindings. Independent left/right paths allow asymmetry.
- A constraint such as `["arm",0,1,1.2,0.055]` compares lengths of segments 0 and 1 to a target ratio and absolute tolerance. The numbers describe an individual design. Population or clinical norms require separate data.
- A web specifies `id`, rail IDs `a` and `b`, and `mirror`. Matching rail stations create a closed thin membrane weighted to both chains. A narrow swept keel makes a horn or claw. Flattened overlapping lenses form scales.
- Admission limits include 64 KiB of guide text, 32 named guide parts, eight webs, 48 expanded components, 96 bones, and eight explicit strokes per part. Mirrored components count towards the expanded limits. New builds allocate a separate collection. A failed construction removes only its own allocations.

## Retopology and skinning

A dense editable source has 24 vertices around each section and six intervals per bone. The deforming cage uses 12 vertices per section and three intervals per bone. At build time a ray from each guide center intersects the dense sculpt, placing the corresponding cage vertex on the actual surface. Radial projection also supports later edits to the source. The cage retains circumferential quad loops across joints and triangular end caps. Skin weights interpolate between adjacent bones across a joint. Membrane vertices interpolate the weights of their two supporting rays. Blender's Armature modifier preserves volume during rotation. [Blender 4.5 Armature modifier API](https://docs.blender.org/api/4.5/bpy.types.ArmatureModifier.html)

The method assumes a single exterior surface along each section ray. Folded or branched surfaces need separate guides. Overlapping parts remain independently editable shells. Fused branch junctions, facial expression loops, finger articulation, IK, corrective muscle simulation and animation-ready character certification remain open.

## Four independent quality gates

Run from the repository root using Blender 4.5 LTS:

```sh
python -m unittest discover -s tests -p "test_*.py"
python scripts/check_blender.py --organic --blender blender
```

On a machine with a display, run `python scripts/check_blender.py --ui --blender blender` to open the installed panel, build the humanoid and verify that Undo and Redo remove and restore the complete assembly.

The installed ZIP constructs both the baseline and candidate for each task. Geometry and pose measurements come from Blender. Distances below use Blender units. The baselines intentionally omit or distort the feature under test.

| Stage and benchmark | Independent acceptance criterion | Baseline → candidate on Blender 4.5.16, Windows x64 |
| --- | --- | --- |
| Form · tapered pod | Mean absolute error of five frontal half-width measurements below 0.01 | Constant-width guide 0.13834 → shaped guide 0.00204 |
| Animal · digitigrade runner | Absolute deviation from the specified hindlimb segment ratio below 0.045, with a labeled hock | Elongated lower segment 0.31453 → corrected landmarks 0.00208 |
| Humanoid · facial relief | Nose depth above two lateral samples increases by at least 0.025 relative to an unsculpted head | 0.01488 → 0.04403 |
| Creature · wing silhouette | All 15 fixed overhead probes intersect the assembled wing interior | Rails alone 0/15 → membrane 15/15 |

All four studies check closed cage edge incidence, minimum polygon area, a majority of quads, normalized weights, and the dense-to-cage reduction. Bilateral components undergo a vertex-by-vertex reflection check. At 33 degrees of rotation, the tested animal hock region, humanoid elbow region and wing skin retained edge lengths between 0.857 and 1.204 times their rest lengths across the three probes. A deliberately overstretched arm must be flagged. The test also projects a manually enlarged sculpt back onto its cage, verifies failed-build cleanup and reopens the saved glider.

The command writes `dist/organic-benchmark.json`, `dist/organic-studies.png` and `dist/organic-glider.blend` alongside the installable ZIP. These measurements cover the supplied poses and shapes. They do not measure likeness, gait, fine anatomy, animation performance across a production pose library or model-provider success rates on free text. Those require a held-out corpus and independent artist/anatomy review.

## Anatomy references and asset provenance

| Source | Application |
| --- | --- |
| [OpenStax, upper limb](https://openstax.org/books/anatomy-and-physiology-2e/pages/8-2-bones-of-the-upper-limb) and [skull](https://openstax.org/books/anatomy-and-physiology-2e/pages/7-2-the-skull) | Joint sequence and positions of orbital, cheek and nasal regions |
| [OpenStax, shoulder and arm muscles](https://openstax.org/books/anatomy-and-physiology-2e/pages/11-5-muscles-of-the-pectoral-girdle-and-upper-limbs) and [pelvic and lower-limb muscles](https://openstax.org/books/anatomy-and-physiology-2e/pages/11-6-appendicular-muscles-of-the-pelvic-girdle-and-lower-limbs) | Relative locations of major muscle masses used for surface studies |
| [University of Minnesota Veterinary Anatomy, canine skeleton](https://vanat.ahc.umn.edu/run/plate4.html) | Angular pelvic limb and digitigrade support |
| [Smithsonian, Bat Facts](https://www.si.edu/spotlight/bats/batfacts) | A membrane supported by elongated rays as a design reference for the fictional wing |

All three base mesh definitions, guide coordinates, sculpt fields and studies were authored for this repository and ship as editable source under GPL-3.0-or-later in the extension. No third-party mesh, scan, texture, illustration, reference image or dataset is embedded. The sources above inform anatomical relationships. The face and wing are stylized. Product review of distribution terms remains part of the existing commercial release process.
