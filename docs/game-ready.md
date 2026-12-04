# Preparing a static game prop

Game Ready prepares a selected Agama asset locally. The output is an editable Blender file, baked textures, the requested interchange files and a per-asset validation report. The source scene stays open throughout preparation. The module uses Blender's bundled Python, NumPy and mesh APIs. It needs no model, server, GPU baker or engine installation.

## Prepare an asset

1. Generate a prop using an existing planner. In Object Mode, select one part of its Agama collection. For a modeling task with a fixed triangle cap, enable **Model to a triangle budget** before submitting the prompt. The server and Blender then include the measured, evaluated triangle count in each quality checkpoint.
2. In **3D Viewport → N → Agama AI**, choose **Game Ready**. Set the engine profile, LOD0 triangle limit, minimum texel density and atlas resolution. Choose zero, one or two additional LODs and the triangle ratio for each. Use zero additional LODs for a prop already at its useful minimum.
3. Choose the pivot, surface error tolerance, collision option and export formats. The format buttons allow multiple selections. Choose an existing output directory and press **Prepare and export**.
4. Open the resulting `Agama_<id>` folder. `Editable.blend` opens with LOD0 visible. Use the Outliner to inspect High Poly, the other game meshes and collision. `maps/` contains PNGs for every visual level. The subdirectories for the chosen formats contain separate files for each LOD.
5. Read `GameReadyReport.json` or press **Copy Game Ready Validation Report**. A failed run reports the unmet criterion. For a shape error, increase the triangle limit or reduce the requested LOD reduction. For a density shortfall, increase atlas resolution or revise the density target.

Preparation runs in a second offline Blender process. Only the selected asset's evaluated vertices, faces, normals, constant material parameters and optional source UVs enter the working folder. Export paths and worker execution are unavailable to the language model. Cancellation, timeout, validation failure or edits to the source snapshot discard the staged package. Publication renames the completed directory to a fresh unique name.

## Geometry and self-correction

The high mesh captures evaluated modifiers and curves, per-corner normals and material assignment as editable geometry. World transforms and the scene's unit scale are applied in metres. A reflected transform reverses winding. The low meshes and hulls share a common origin at the base center, bounds center or scene origin.

The reducer can reconstruct a dense rectangular shell as six quads. It also merges coplanar patches while keeping creases and material boundaries where possible. General meshes use bounded collapse simplification to meet an allocated share of the asset's budget. The report names the operation for each part. Generic simplification does not provide deformation loops or artist-directed quad topology.

Candidate surfaces are compared with the high surface in both directions using sampled vertices and face centers. The error limit is a fraction of each part's bounding-box diagonal. A repair must reduce a failing criterion without increasing another beyond tolerance. Up to three reduction attempts are available per part and level. A part that misses its target stops the package. The default tolerance is 8%. The metric samples surface distance and does not measure every point or guarantee identical silhouettes.

For server-planned modeling, the optional v2 `triangle_budget` requires quality feedback and is validated in both processes. `modifier.decimate` adds a non-destructive collapse modifier. A first blockout can be measured above budget. Subsequent numerical regressions are subject to checkpoint rollback and completion requires meeting the budget. UV and export diagnostics are performed by the offline preparation worker.

## UVs, texel density and baking

- Each visual LOD gets a unique atlas. Blender unwraps by face angle, balances island scale and packs with a resolution-dependent two-pixel margin setting. The validator detects invalid coordinates, zero UV area and positive-area triangle intersections. Edge or corner contact is allowed. A failed layout gets one alternative packing attempt with concave outlines under the same quality comparison.
- Texel density is measured per triangle as resolution times the square root of UV area divided by surface area in square metres. Set a minimum from zero to 10,000 pixels/metre. The report records the minimum, maximum, coverage and number of triangles below the target. Atlas sides range from 64 to 1024 pixels.
- **Require valid source UVs** also checks the active UV layer of each source mesh. An artist can assign the same positive integer in the face attribute `agama_uv_stack` to intentionally stacked triangles. Only exactly matching UV footprints in that group are exempt. Partial intersections and unmarked duplicates fail. The generated bake atlas always requires unique interiors. LOD atlases sample separate images and collision meshes need no UVs.
- The baker rasterizes low triangles in UV space and projects texels onto the nearest evaluated high triangle of the corresponding part. Interpolated high normals are encoded in the low mesh's tangent frame. Ambient occlusion casts twelve deterministic hemisphere rays per covered texel against the complete high asset, with radius one quarter of the largest low-mesh dimension. Base color, roughness and metallic come from the projected high material. A two-texel edge dilation reduces bleeding.
- Base color uses sRGB. Normal and packed material maps use linear data. The ORM map stores occlusion, roughness and metallic in R, G and B. The Unity companion mask stores metallic in R, occlusion in G and smoothness in A. Unreal receives a DirectX normal companion with inverted green. The glTF material follows the glTF tangent normal convention in both profiles.

The supported inputs are opaque static props with constant base color, metallic and roughness. Texture graphs, layered shaders, emission, transparent surfaces, animated meshes and arbitrary high-to-low cage authoring are outside this workflow. Bake projection is nearest-surface and can require inspection on thin, closely spaced surfaces. An asset with tiny details may need a higher resolution. Limits include 12 components, 24,000 evaluated source triangles and a five-minute preparation deadline.

## Engine import

| Profile | Geometry and project setup |
| --- | --- |
| Unity | FBX uses Y-up and metre-scale geometry with unit metadata. Import LOD files at a consistent scale and assign their renderers to an LOD Group. Add the separate collision geometry as convex MeshColliders and disable its renderers. For a metallic workflow, set BaseColor as sRGB, Normal as a normal map and UnityMask as linear data. Assign the mask to the metallic/smoothness and occlusion inputs supported by the project shader. |
| Unreal Engine | FBX uses Z-up with X-forward axis metadata. LOD0 FBX includes per-part `UCX_Prop_LOD0_nn` hulls. Enable custom collision import and import the other files as static mesh LODs. Use BaseColor, linear ORM and NormalDX for an engine material. Check placement and collision in the Static Mesh Editor. |
| glTF 2.0 / GLB | Both use the format's metre units and Y-up conversion. Each LOD is a separate ordinary asset with a metallic-roughness material, tangent normal map and occlusion. Collision geometry is delivered separately. The importing engine needs a suitable glTF importer. |

Collision generation builds one closed convex hull per component. A hull above 255 triangles falls back to an enclosing box. A planar component cannot supply a volumetric hull and can be exported with collision disabled. The report lists each collision method and triangle count. FBX pipelines vary in their material interpretation. Engine-specific masks are included for explicit binding. Engine LOD screen thresholds, shader choice and physics behavior require project-level checks. [Unreal static mesh import](https://dev.epicgames.com/documentation/en-us/unreal-engine/fbx-static-mesh-pipeline-in-unreal-engine) · [Blender 4.5 UV operations](https://docs.blender.org/api/4.5/bpy.ops.uv.html)

## Verification

The worker relocates the package, resets Blender data and reimports each exported mesh file. It compares object identities, triangle counts, world bounds, pivot and bidirectional vertex-position drift. Imported visual meshes must retain valid UVs, density, material links and readable images at the selected resolution. The glTF output must contain UVs, tangents and the PBR texture bindings. The worker also reopens the editable master and checks for packed images and both mesh collections.

From the repository root with the developer environment active, run

```sh
python -m unittest discover -s tests -p "test_*.py" -v
python scripts/check_blender.py --blender blender --game --planner demo --agent brief --ui
```

Omit `--ui` for background-only CI. The installed-ZIP suite creates a curved metal knob and a subdivided rectangular plinth. It checks both engine profiles, all three formats, actual baked pixel channels, LOD reduction, isolation, cancellation and failure cleanup. A second marker asset checks centimetres, a reflected transform and explicit source UV stacking. The test runner writes the verified two-profile example to `dist/game-ready-example.zip`.

The report's pass status describes these Blender-side technical checks. Unity and Unreal Editor import, collision behavior in physics simulation, LOD transitions and in-engine material appearance require verification with the project's actual editor versions.
