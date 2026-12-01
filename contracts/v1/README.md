# Modeling commands v1

A planner returns one UTF-8 JSON object with integer `version` equal to 1 and a non-empty `commands` array. Each command has exactly two fields, `tool` and `args`. All listed arguments are required. The executor receives the payload and a separate caller-issued job ID of 32 lowercase hexadecimal characters. The same bytes and job ID identify a retry. The [example plan](example.json) creates a cube, insets one face and inspects it. The [allowlist and field validators](contract.py) are the executable specification. Both the development server and the extension validate the model plan.

Lengths are in Blender units. RGB channels are scene-linear. IDs match `[a-z][a-z0-9_]{0,31}` and must be unique at creation. Resource arguments reference a preceding creation in this job. Face indices are zero-based positions in the current editable mesh. A topology edit can change later face indices.

| Tool | Arguments and effect |
| --- | --- |
| `primitive.create` | `id`, `shape` set to `cube` or `cylinder`. Creates a unit cube or a 16-sided capped cylinder of unit diameter and height. |
| `mesh.create` | `id`, `vertices` (3–256 triples), `faces` (1–256 index lists with 3–16 corners each). Coordinates range from −100 to 100. Duplicate faces, repeated indices, missing vertices and zero-area faces are rejected. |
| `object.transform` | `object`, `location` in [−100, 100], XYZ Euler `rotation_deg` in [−360, 360], `scale` in [0.001, 100]. Each vector has three components. Replaces all three transforms. |
| `mesh.extrude` | `object`, `face`, `distance`. Moves the new cap along its local face normal. |
| `mesh.inset` | `object`, `face`, `thickness`. Insets one base face. |
| `modifier.bevel` | `object`, `width`, integer `segments` from 1 to 3. |
| `modifier.mirror` | `object`, `axis` set to `X`, `Y` or `Z`. Mirrors about the local origin. |
| `modifier.subdivision` | `object`, integer `levels` from 1 to 2. Sets viewport and render levels. |
| `material.create` | `id`, RGB `color`, `metallic`, `roughness`. All channels range from 0 to 1. Creates a Principled material. |
| `material.assign` | `object`, `material`. Sets the object's single material slot. |
| `collection.create` | `id`. Creates a child of the job collection. |
| `object.collect` | `object`, `collection`. Moves an owned object to an owned child collection. |
| `object.inspect` | `object`. Returns the base mesh report at this step. Final inspection also measures evaluated geometry. |

Distance, thickness and bevel width range from 0.0001 to 10. Face indices range from 0 to 4095 and must exist when the edit runs. The job allows at most 64 KiB of input, 64 commands, 16 objects, eight materials and eight child collections. Each object permits one live modifier and up to 4096 base face corners. Unknown fields, duplicate JSON keys, booleans in numeric fields and non-finite numeric inputs are rejected.

The decoder accepts at most eight nested JSON containers. It checks this limit before constructing the plan. Brackets inside quoted strings do not count.

## Result

Every result contains `version`, `job_id` and `status`.

- `completed` includes the collection name, ordered step results and final object reports. Each step records its zero-based index, tool and affected ID. An inspection step adds an `inspection` object.
- `already_applied` includes the current collection name. This acknowledges a retry and preserves intervening user edits.
- `error` includes an `error` object with a stable `code`, an English `message` and a zero-based `step` where available. For example, a missing resource returns `unknown_reference`. Envelope and final-inspection failures have a null step. A failed transaction leaves no job-owned allocations.

The scope of replay detection and inspector fields is described in the [architecture notes](../../docs/architecture.md).
