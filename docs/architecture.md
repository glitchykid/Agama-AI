# Product foundation

## One local job

The user runs Generate in Object Mode. The operator assigns a fresh UUID and gives the prompt to a planning provider. The provider returns UTF-8 bytes containing a v1 command sequence. The executor validates the entire sequence, runs it in order, links the new collection, inspects the actual Blender data and returns a structured result. The panel displays the collection name and evaluated triangle count.

| Component | Responsibility and reason |
| --- | --- |
| `provider.py` | `PlanningProvider.plan(prompt) -> bytes` is independent of Blender. The local fixture constructs one decorative asset. Another provider can produce the same wire format. |
| `contract.py` | Owns tool names, parameter schemas, reference checks and resource limits. The standard library suffices for the small closed contract. |
| `modeling.py` | Explicitly maps each tool name to its reviewed implementation. A job holds direct references to its own Blender data blocks. |
| `execution.py` | Owns the preflight, main-thread check, deadline, cancellation checkpoints, commit and rollback. |
| `inspector.py` | Reads editable geometry through Mesh and BMesh, then asks the dependency graph for evaluated geometry. Temporary evaluated meshes are released after measurement. |
| `ui.py` | Registers the viewport panel, transient window-manager state and a single undoable operator. Blender handles translation of static labels. Dynamic status templates use Blender's translation API. |

The extension uses Blender's data API for collection links, objects, meshes, materials and modifiers. Extrude and Inset use BMesh on an owned base mesh. UI selection, active object and mode can therefore remain under the user's control.

## Wire contract and scope

Each command may reference only earlier resources of the correct type in the same plan. All object, material and child-collection IDs share a job-local namespace. A mesh object carries its creation ID and job UUID as custom properties. Renaming a Blender data block does not change this pair. Blender display names may receive numeric suffixes. The root collection carries the job UUID and the SHA-256 digest of the accepted payload. Details and a runnable example are in the [v1 contract](../contracts/v1/README.md).

The job initially owns an unlinked collection. It records each allocated collection, object, mesh and material, including allocations made before a tool finishes. After the last tool succeeds, the executor links the root into the scene and inspects every generated object. Errors during either tools or final inspection remove those allocations by reference. Generate uses Blender's Undo stack after success. Disabling the extension removes its UI and classes. Geometry and materials are ordinary Blender data blocks.

Calling the executor again with the same job ID and exact bytes returns `already_applied` while the tagged collection is present anywhere in the current scene. Different bytes with that ID produce `job_conflict`. Deleting the collection or removing its tags discards this local record. Undo also removes the record, which allows intentional reapplication. Each user click requests a new job.

## Cost and threading

The wire decoder bounds bytes, commands, object counts, mesh input, modifier complexity and edit growth. The executor checks a ten-second elapsed-time budget and an optional cancellation callback between commands and during final inspection. A running native Blender operation has to return before a checkpoint can act. The fixed UI demo runs synchronously on the main thread. The UI offers one-step Undo after generation.

No network request participates in this path. A future remote planner must run I/O outside Blender's main thread, cap response bytes while reading, respect online-access settings and obtain consent for scene data. It must dispatch validated work back to the main thread. The service will own provider access, budgets and entitlements. Its dependency boundary is the versioned wire contract.

## Inspector semantics

`base` counts vertices, edges, polygons and tessellated triangles on the editable mesh. `base_bounds` measures base vertices after applying the object's local transform. Job objects are unparented. `evaluated` repeats the counts after modifiers. `world_bounds` contains the world's axis-aligned minimum, maximum and dimensions from evaluated vertices. Distances use Blender units. Transform rotations in the report use degrees.

The report includes job and object IDs, Blender name, type, location, rotation, scale, material slot names and modifier names/types. Base integrity counts boundary and non-manifold edges, inconsistent manifold winding, loose vertices and faces of area at most 1e-12. It also checks coordinates for finiteness. Some assets intentionally have open boundaries. A closed mesh may still self-intersect or have poor visual quality. The caller needs asset-specific criteria for those decisions.

## Licensing boundary

The extension manifest identifies GPL-3.0-or-later. The ZIP contains its complete Python source and the GNU GPL v3 text in `LICENSE`. Review the extension licensing and source-distribution process with the owner before public distribution. The monorepo has no blanket license. A future hosted service and website require separate licensing decisions. Public marketplace submission, model/provider terms and third-party asset clearance remain future distribution work. [Blender licensing FAQ](https://www.blender.org/support/faq/) · [Blender license](https://www.blender.org/about/license/) · [Extensions terms](https://extensions.blender.org/terms-of-service/)

## Blender API references

- [Blender 4.5 BMesh operators](https://docs.blender.org/api/4.5/bmesh.ops.html)
- [Blender 4.5 Mesh data and triangle tessellation](https://docs.blender.org/api/4.5/bpy.types.Mesh.html)
- [Blender 4.5 extension CLI](https://docs.blender.org/manual/en/4.5/advanced/command_line/extension_arguments.html)
