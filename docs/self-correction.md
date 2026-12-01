# Self-correction for editable props

The iterative Blender modes share a quality gate. For each task the planner declares the parts, dimensions, centers and optional mirror or clearance constraints. Blender validates the plan, executes a bounded batch on the owned parts and inspects the actual result. The accepted targets remain fixed for the duration of the task. The next planning request includes the retained observations, deviations and the previous outcome.

## Try a repair without model credentials

1. Start the paired demo server and select **Dimensional brief** in the Agama AI panel. [Pairing instructions](../backend/README.md)
2. Generate `Bookends: left cube 1x1x1 at -1,0,0; right cube 1x1x1 at 1,0,0 mirror left`.
3. Select the right bookend in Object Mode. Move it toward the left bookend along X. Enable **Edit active Agama asset**, keep the original brief and submit it again.
4. Inspect the restored position and the panel's count of open checks. Click **Copy quality report** for JSON with the original prompt, frozen targets, suggested steps, tools, per-check residuals before and after each attempted batch, retained values, server usage and the terminal outcome. The report lives in the current Blender session.

## What the engine measures

| Evidence | Decision |
| --- | --- |
| Missing part ID, evaluated size and center | Check each axis separately. The size tolerance is the greater of 0.005 Blender units and 4% of target size. Center tolerance is 0.02 units. |
| Relative dimensions and X reflection | Compare the largest and smallest actual-to-target axis ratios with a 1.07 threshold. For declared mirror pairs, compare reflected centers, dimensions and bidirectional samples of evaluated vertices. |
| Editable mesh health | Count loose vertices, zero-area faces, inconsistent manifold winding and non-manifold edges excluding open boundaries. Non-finite or oversized geometry fails admission. |
| Contact between parts | Test evaluated world-space triangles for pairs with overlapping bounds. A declared `clear_of` relation or a gap greater than 0.02 units between the target boxes makes interpenetration a defect. Designed joints can overlap. A bounded containment check handles disconnected closed shells. Pairs beyond the work budget remain unresolved when clearance is required. |
| Reference and visual findings | One optional multiview review stays attached to its revision. When the user selects **Enforce aligned front silhouette**, Blender also compares the foreground masks before and after each candidate locally. It uses 128×128 front clay frames and normalized mask intersection over union (IoU). Completion requires IoU of at least 0.78. |
| Original request | The dimensional solver checks identifiers, declared sizes, positions, mirror constraints and the base shape of requested cubes and 16-sided cylinders. With a configured real provider, a separate completion call compares the original text to observations, fixed targets and any dated visual findings. It can request a scoped repair or report insufficient evidence. |

The geometry gate uses the excess beyond each tolerance. A candidate that introduces a defect or increases any measured residual is rolled back, even if other criteria improved. A newly created part gets its first dimension and placement measurements at blockout. New topology defects and unintended contacts still block acceptance. A repair must strictly reduce at least one residual or improve a confirmed visual measure. A lower aligned silhouette score blocks any stage. Multimodal opinions about style or materials remain advisory.

## Repair tools and stopping rules

The planner can create a missing component, reposition or resize a part, clean loose or degenerate mesh elements and inconsistent winding, or fit a damaged mesh to a declared reflected partner. The mirror operation requires unambiguous vertex and face correspondence. The partner stays read-only. Existing reviewed vertex, curve, material and modifier tools remain available. A measurement-only checkpoint permits final inspection of an already conforming asset.

Blender compares candidates before committing a checkpoint. On rejection it restores the prior data, transforms and modifier stack, removes new resources, then verifies the local geometry fingerprint. Earlier accepted checkpoints remain editable. A local edit made while a server decision is pending invalidates its fingerprint.

| Bound | Behavior |
| --- | --- |
| 3 correction attempts | Counts issued corrections including rejected batches and work on outstanding defects during an edit. |
| No progress | The dimensional solver stops on a repeated failed strategy. The server stops after two consecutive failed batches. Unsupported repairs and uncertain semantic evidence require review. |
| 8 planning, vision and verification calls, 180 seconds per task | The task ends at the first exhausted bound. Cancellation keeps the last accepted geometry. |
| Estimated USD 0.20 per task, USD 0.08 for follow-up planning and semantic checks | The server reserves each call against configured token rates and records reported usage. The optional multimodal review shares the total task budget. Demo calls use zero model tokens. These are development limits. |
| 12 parts, 24,000 evaluated triangles and 64 MiB modeled geometry working set | Contact inspection admits up to 500,000 triangle pairs per inspection, with bounded shell and ray checks. Visual diagnostics admit up to 4,000 triangles. |

## Reproduce the acceptance cases

From a Python environment with the backend requirements installed and Blender 4.5 on PATH, run

```sh
python -m unittest discover -s tests -p "test_*.py" -v
python scripts/check_blender.py --blender blender --planner demo --agent brief --ui
```

The runner builds and installs the ZIP in an isolated profile. It creates each damaged model from versioned geometry fixtures, submits a dimensional brief to a disposable server, and checks the retained geometry and stable object identities. The windowed check also exercises the quality summary and Undo/Redo. [Fixture descriptions](../tests/fixtures/repair_cases.json) · [Blender regression checks](../tests/blender_quality.py)

- A damaged pedestal has a loose vertex, a zero-area face and inconsistent winding.
- A pair of sensors overlaps, one sensor has the wrong proportions, and a cap is missing.
- A pair of bookends has matching boxes but one distorted corner.
- A front reference conflicts with a resize. A separate mixed-outcome batch improves size while introducing a placement error. Both must restore the original state.
- A cube with the requested cylinder dimensions requires review. A fully enclosed component is detected even without crossing triangles.

On Windows x64 with Blender 4.5.16 LTS, the pedestal went from four open criteria to zero, the sensors from eight to zero, and the bookends from two to zero. The conflicting resize reduced front silhouette IoU from 1.00 to 0.50 in the candidate. Blender restored the original geometry and retained the 1.00 score.

## Scope of verification

The free solver accepts the documented dimensional grammar. Real-model semantic and artistic judgment require credentialed evaluation on held-out requests. A missing feature outside the frozen targets can require another task. The collision check works between declared parts and does not test a mesh against itself. Sampled symmetry, base primitive recognition and normalized silhouettes each cover limited classes of defects. Lighting, UVs, global normal orientation, hidden detail, distribution over views and final material quality require separate evidence. [Visual diagnostic scope](visual-review.md)
