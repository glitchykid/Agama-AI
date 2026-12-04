# Product foundation

## Offline generation

The user runs Generate in Object Mode. The operator assigns a fresh UUID and gives the prompt to a planning provider. The provider returns UTF-8 bytes containing a v1 command sequence. The executor validates the entire sequence, runs it in order, links the new collection, inspects the actual Blender data and returns a structured result. The panel displays the collection name and evaluated triangle count.

| Component | Responsibility and reason |
| --- | --- |
| `provider.py` | `PlanningProvider.plan(prompt) -> bytes` is independent of Blender. The local fixture constructs one decorative asset. Another provider can produce the same wire format. |
| `contracts/v1/contract.py` | Owns tool names, parameter schemas, reference checks and resource limits. The extension includes a verbatim copy to support native ZIP builds. CI checks the two copies. |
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

## Server-planned generation

**Blender → loopback FastAPI → configured model → validated plan → Blender.** Per-owner pairing credentials protect the local development listener. The server holds model credentials in its process environment. Both endpoints use the standalone, standard-library v1 and v2 validators. The extension validators' GPL-3.0-or-later notices also apply to the shared copies.

The user explicitly submits the prompt and can opt into a numeric summary of the active mesh. The extension checks Blender online access before submitting. A fixed Python child process performs bounded HTTP outside Blender. It receives the pairing token over stdin, reads the request from a private temporary file, unlinks that file and writes a bounded result. A Blender timer observes completion. Closing the pipe signals cancellation. Blender rechecks the originating window, scene, mode and online-access state before applying each plan through an undoable operator.

FastAPI validates request size and fields before creating an in-memory job. The async provider interface takes a prompt and inspector metrics. The real adapter sends the v1 tool reference and returns model text and reported usage. Every provider result goes through server-side validation. Invalid or incomplete output fails the job. The extension revalidates the envelope and the plan before passing the bytes to the transactional executor. Retry identity is scoped to the dev server's short-lived in-memory record and the scene's job collection. [Server configuration, limits and job API](../backend/README.md)

## Iterative planning

V2 adds a server-owned task state machine and a Blender-owned checkpoint on the collection. The planner declares measurable part targets once. Its later tool choices depend on reported geometry, deviations and any tool error. A failed batch restores touched data blocks and transforms. The next planner call receives the failed commands and may choose a new strategy. Freezing the targets prevents accepting a bad result by changing the goal. The short task lifetime keeps the service independent of Blender and external job infrastructure. [Agent protocol, resource limits and trade-offs](autonomous-modeling.md)

## Quality assessment

The extension and service share the pure quality policy in `contracts/v2/quality.py`. Blender inspects both sides of each transaction and owns rollback. The service validates acknowledged measurements, enforces repair and cost limits, and requests an independent semantic check before a live task finishes. The inspector supplies geometry health, base primitive profiles and bounded contact evidence. The session report records the retained measurements and the reason for each decision. [Quality gate and acceptance scenarios](self-correction.md)

## Visual feedback

The optional v2 task fields `review_requested` and `review_stage` authorize one image-bearing feedback message. The server expects the image bundle only on the agreed successful checkpoint. Unchanged retries reuse the existing acknowledgement. The backend builds the image message and validates findings before exposing `visual_review` to the planner and panel. The diagnostic renderer owns its cameras, depth buffers and lighting entirely outside the Blender scene. [Rendering, data boundaries and budgets](visual-review.md)

## Game Ready preparation

Game Ready snapshots only the selected owned asset and applies its unit conversion, transforms and pivot to editable copies in an offline Blender worker. That worker performs surface reconstruction, budgeted simplification, UV packing, CPU projection baking, export and isolated reimport. The local worker and the server modeling loop reuse the same per-criterion regression policy. The server has no access to export paths. The extension publishes a new package after rechecking the source snapshot. [Geometry, texture, import and failure criteria](game-ready.md)

## Inspector semantics

`base` counts vertices, edges, polygons and tessellated triangles on the editable mesh. `base_bounds` measures base vertices after applying the object's local transform. Job objects are unparented. `evaluated` repeats the counts after modifiers. `world_bounds` contains the world's axis-aligned minimum, maximum and dimensions from evaluated vertices. Distances use Blender units. Transform rotations in the report use degrees.

The report includes job and object IDs, Blender name, type, location, rotation, scale, material slot names and modifier names/types. Base integrity counts boundary and non-manifold edges, inconsistent manifold winding, loose vertices and faces of area at most 1e-12. It also checks coordinates for finiteness. Some assets intentionally have open boundaries. A closed mesh may still self-intersect or have poor visual quality. The caller needs asset-specific criteria for those decisions.

## Render Ready

The panel captures the output destination, quality budget and optional licensed environment when the user starts the job. It passes this intent to the existing bounded modeling task or takes a snapshot of a selected Agama asset immediately. Successful model validation starts a factory-profile Blender worker. Only the evaluated asset, finite settings and explicitly chosen HDRI cross that boundary. Both presentation and game preparation use the same offline worker launcher. The presentation worker owns its camera, shader graphs, animation, files and lights. It evaluates preview pixels locally, retains the better measured setup and renders the full-size output. The main process enforces the deadline and checks the source fingerprint before publishing. No backend schema change or hosted image transmission is required. [Workflow, preset storage and limits](render-ready.md)

## Private experience storage

The authenticated owner scopes v1 jobs, v2 tasks and PostgreSQL transactions. Per-task capture and recall are independent. The server archives issued batches and measured checkpoint outcomes in immutable episode evidence, and deduplicates abstract strategies within each owner. Database ratings carry revisions. Before the first planning call the server retrieves a bounded compatible selection. Only the abstract strategy enters the planner context. A dimensional planner uses measured unit extents to adapt scale to new targets. Earlier command batches retain no execution authority. Raw images are transient. [Memory lifecycle and benchmark](experience-memory.md)

## Licensing boundary

The Game Ready modules are distributed as source inside the GPL extension and use the Blender installation's existing libraries.

The extension manifest identifies GPL-3.0-or-later. The ZIP contains its complete Python source and the GNU GPL v3 text in `LICENSE`. Review the extension licensing and source-distribution process with the owner before public distribution. The monorepo has no blanket license. A future hosted service and website require separate licensing decisions. Public marketplace submission, model/provider terms and third-party asset clearance remain future distribution work. [Blender licensing FAQ](https://www.blender.org/support/faq/) · [Blender license](https://www.blender.org/about/license/) · [Extensions terms](https://extensions.blender.org/terms-of-service/)

## Blender API references

- [Blender 4.5 BMesh operators](https://docs.blender.org/api/4.5/bmesh.ops.html)
- [Blender 4.5 Mesh data and triangle tessellation](https://docs.blender.org/api/4.5/bpy.types.Mesh.html)
- [Blender 4.5 extension CLI](https://docs.blender.org/manual/en/4.5/advanced/command_line/extension_arguments.html)

## Skill publication boundary

The server resolves per-owner immutable skill revisions to ordinary v2 tools before dispatch. Discovery, isolated Blender experiments and developer promotion live outside the planner API. Transactional PostgreSQL state binds the approved recipe to its source tasks, runtime fingerprint, baseline and evaluation. Source withdrawal removes dependent revisions. [Lifecycle and verification](skill-evolution.md)

## Commercial website

Next.js App Router and TypeScript pre-render the English product pages in the web directory. Static hosting keeps public browsing independent of Blender, backend availability and user data. A shared layout and typed navigation action provide an entry point for the optional account-enabled host. Owner-approved origins control indexing. Legal drafts are local files outside the route tree, source control and static export. [Website guide](../web/README.md)


## Browser accounts and modeling identity

The optional single-process host dispatches account pages and device authorization to Django, modeling APIs to FastAPI, and public pages to the static Next.js export. Django and allauth own password hashing, CSRF, email flows and web sessions. Django OAuth Toolkit issues a scoped token for each browser-approved Blender connection. FastAPI maps its digest to a verified account on every request. Each admission creates a PostgreSQL history row with a unique owner, workflow and job ID. Background work records measured usage, including tasks whose clients disconnect. The extension receives credentials through anonymous pipes and holds the access token in process memory. A separate support permission grants aggregate status counts. [Setup, design boundaries and tests](accounts.md)


## Subscription and inference accounting

The account service hands checkout and portal navigation, signed events and periodic reconciliation to a replaceable billing provider. The sandbox records outgoing deliveries before projecting receipts into monthly PostgreSQL funding periods. The receipt, period and initial ledger entry commit atomically. An account row, job reservation and the model adapter connect both modeling APIs to the same charge policy. Each call is marked before dispatch and measured at the provider boundary. Settlement locks the original period, charges known tokens once and returns the unused hold. Unknown provider usage stays pending until receipt reconciliation. [Sandbox lifecycle, ledger and cost reports](billing.md)

## Private beta boundary

PostgreSQL serializes seat reservations and redemption. The account host checks current membership for browser and device access. Consent and diagnostic writes lock the same seat so withdrawal erases earlier samples and blocks later writes. Durable operational job and cost records remain separate. The single worker retries terminal updates and reconciles interrupted work on startup. [Pilot operation, recovery and limits](private-beta.md)

## Organic modeling and rigging

The server validates the organic.loft tool through the standalone v2 contract. Blender creates an editable mesh inside the existing transactional asset scope. The separate local guide describes ordered landmarks, semantic roles, parent segments, sculpt fields, mirrored structures, wing rails and ratio constraints. One construction path produces a dense source, projected cage and armature with normalized weights. Isolating each build preserves existing assets and lets artists compare rest shapes and posed results. [Guide format, topology, limits and benchmarks](organic-modeling.md)

## Phase 16 / Neural fine-tuning research

The research CLI reads explicitly released, externally reviewed experience exports. It projects them into coarse repair measurements and labels. A supervised offline worker learns adapters separately from the Blender extension and hosted planner. Dataset snapshots and model artifacts are content-addressed. The experiment registry owns a private shadow pointer and records allocation consumption, held-out exposure, promotion and rollback. [Admission policy, architecture and evaluation](neural-fine-tuning.md)
