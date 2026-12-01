# Autonomous modeling in Blender 4.5 LTS

## Run a first task

Install the Phase 03 ZIP, enable online access and pair the local server with the extension. The development server accepts a single developer on numeric loopback. [Build and install](../README.md#build-and-install) · [Server setup and pairing](../backend/README.md#pair-a-local-blender-session)

For a free, reproducible run, set `AGAMA_PROVIDER=demo`, start `python -m backend` and select **Dimensional brief** in **3D Viewport → N → Agama AI**. Paste the pairing token, enter the following text and click **Send and Generate**.

```text
Bridge shelf: deck cube 1.24x0.42x0.135 at 0,0,0.8; west cube 0.12x0.35x0.74 at -0.5,0,0.37; east cube 0.12x0.35x0.74 at 0.5,0,0.37 mirror west
```

The local solver interprets a list of parts in Blender units. Each part has a lowercase ID, a cube or cylinder, XYZ dimensions and a world-space center. An optional mirror partner refers to another declared ID. The solver lays out a coarse blockout, measures it, corrects the scale using the evaluated extents and bevels exposed edges. It uses the same service, execution engine, inspector and checkpoints as live planning. It requires the user to supply the decomposition.

To edit the shelf, select the deck or either support in Object Mode, enable **Edit active Agama asset**, and submit the following request. Open the Outliner and check the deck and both uprights afterward.

```text
resize deck to 1.53x0.42x0.135
```

For free-text requests, configure the OpenAI or compatible provider on the server. Set both rate variables to the provider's input and output prices in USD per million tokens. Use zero only for a genuinely free endpoint. In PowerShell, before starting the server:

```powershell
$env:AGAMA_INPUT_USD_PER_M = Read-Host "Input USD per million tokens"
$env:AGAMA_OUTPUT_USD_PER_M = Read-Host "Output USD per million tokens"
python -m backend
```

Select **Autonomous AI**. For example, request a desktop folio perch with a backstop, a front lip and a round token rest. The model chooses part IDs, dimensions, layout and tools. For a follow-up, select a generated part, enable **Edit active Agama asset** and ask to make the backstop taller. Both creation and refinement explicitly submit the prompt and scoped part metrics to the selected provider. Metrics include stable part IDs, transforms, evaluated dimensions, centers, triangle counts, modifier presence, editable topology counts, up to six face normals and sampled mirror matches. Coordinates used for reflection checks stay in Blender.

## Task lifecycle

1. FastAPI creates a task. The first accepted decision decomposes the request into measurable targets, with optional mirrored pairs, and declares an ordered work plan with part IDs and a goal per stage. A refinement can target a subset of the selected asset. Later batches can modify only declared parts.
2. Blender validates the decision and checks the collection against its local geometry fingerprint. It executes one bounded batch on the main thread. The viewport panel shows the applied stage, the planner's reason or tool error, cumulative usage and elapsed time.
3. Blender evaluates the dependency graph and reports its measurements. The server checks the revision, expected part IDs and declared tolerances. The planner receives the original request, current and initial measurements, last commands, tool errors, previous work plan, prior stages and outstanding deviations. It can replace the remaining sequence at each revision.
4. The planner can add details, correct a part in place or change a failed batch. Every accepted batch creates a Blender Undo step. A batch that fails restores its original mesh or curve data, transforms and modifier stack, removes new data and remeasures the checkpoint.
5. Completion requires an accepted detail step, feedback after the last operation, and measurements within target tolerances. Blender independently checks completion against its current asset. **Cancel** retains the last accepted geometry. Loading another file, switching the originating scene, or changing the measured asset while waiting stops the task.

The backend retains task history in memory. A server restart or network interruption can end the active task. Its accepted geometry and collection tags can be saved in the ordinary blend file. To continue, select a part and submit a new refinement. The service never saves or overwrites the user's blend file.

## API v2

The v1 pairing and loopback restrictions also protect these endpoints. All bodies and responses use JSON.

| Route | Request or result |
| --- | --- |
| `POST /v2/tasks` | `job_id` (32 lowercase hex), `mode` (`agent` or `brief`), `prompt` (1–512 characters), `editing` and initial `observation`. New assets start with an empty observation. |
| `GET /v2/tasks/{id}` | Snapshot with provider, revision, targets, decision, usage and status. Status is `planning`, `awaiting_blender`, `completed`, `failed` or `cancelled`. |
| `POST /v2/tasks/{id}/feedback` | Acknowledge the issued revision with `job_id`, `revision`, actual `observation` and either a short rollback `error` or JSON null. Identical retries of the last acknowledgement return the current snapshot. Conflicting or stale submissions receive HTTP 409. |
| `DELETE /v2/tasks/{id}` | Cancel planning or an outstanding batch. Terminal tasks return their existing state. |

The initial task submission is idempotent for the same ID and input. Decisions contain `stage`, `reason`, `targets`, remaining `steps` and allowlisted `commands`. Both sides validate exact fields and numeric bounds. The installed extension includes a byte-for-byte copy of the server-side contract. [Decision reference](../contracts/v2/planner.md) · [Contract implementation](../contracts/v2/agent_contract.py)

## Measurement and budgets

| Check | Bound |
| --- | --- |
| Part size and proportions | Positive world AABB extents. Absolute axis error up to the greater of 0.005 units or 4% of target. Largest measured-to-target axis ratio at most 1.07 times the smallest. |
| Placement and reflection | Centers within 0.02 units per axis. Mirrored partners across world X=0 must have matching extents and centered reflected vertex samples within 0.02 units in both directions. Up to 256 sampled vertices per direction. |
| Planning | At most 8 planning rounds including rejected decisions and finish, 32 commands in one batch, 12 parts, 180 seconds per task, 45 seconds for one planning interval. |
| Geometry | At most 24,000 evaluated triangles per asset, 4,096 editable mesh corners per part, one bounded modifier per mesh. Curves use beveled 3D polylines with up to 48 controls. |
| Working set | 64 MiB conservative geometry work estimate based on element counts, attributes and modifier expansion. This limits admitted work. Actual Blender process memory also includes the open scene, dependency graph and Undo history. |
| Execution | Five seconds per batch checked between tools and after inspection. A single native Blender operation must return before cancellation or timeout can take effect. |
| Cost | USD 0.20 estimated per task. The server reserves for input bytes, message overhead and up to 4,096 output tokens before each model call. Reported usage is accumulated even for rejected decisions. Missing usage stops the task. Provider billing can differ from the estimate, including for interrupted calls. |

The current quality checks measure part envelopes and sampled symmetry. Self-intersections, arbitrary symmetry planes, appearance and semantic agreement with the original prompt require additional evaluation. Existing assets must have unique owner tags and supported editable geometry, transforms and modifier stacks. Linked, parented, animated or shared objects are outside the editing scope.

## Reproduce acceptance checks

Run from the activated server environment with Blender on PATH, or replace its executable name with a path. The first command builds and tests the installed ZIP using the local solver. The second runs the window event loop and verifies Undo/Redo. The last command requires an explicitly configured real provider and sends four potentially billable tasks, each with its own budget.

```sh
python scripts/check_blender.py --blender blender --agent brief
python scripts/check_blender.py --blender blender --planner demo --ui
python scripts/check_blender.py --blender blender --agent live
```

The fixed input set covers furniture, an instrument stand and an invented desk accessory, plus a targeted resize. Tests check measured dimensions independently of the model-declared targets and check object identity during refinement. The offline and one-shot suites continue to run independently. The uncredentialed tests exercise real Blender tools and protocol behavior. A live run is still required to establish free-text generation quality. [Requests and acceptance dimensions](../tests/fixtures/agent_prompts.json)
