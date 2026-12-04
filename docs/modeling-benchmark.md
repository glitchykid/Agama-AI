# Professional Modeling Benchmark v1

Seventeen frozen English briefs test five levels. Each has one world-space extent in metres (±10%), two task-specific inspection criteria, two distinct art-direction criteria and a game or render workflow. Read the full prompts and criteria in the [versioned catalog](../research/modeling/catalog.py) or open the HTML report. The live operator receives the prompt only. No benchmark-specific generator, reference mesh or exemplar is supplied. Categories such as the dagger and lamp overlap historical fixtures, so category novelty cannot be claimed. Keep the briefs out of skill authoring, prompt tuning and model training. Reserve new unpublished prompts for a later generalization study.

| Level | IDs | Inspection emphasis |
|---|---|---|
| 1 | mug, stool, lamp | Hollow features, connected parts, stable support and materials |
| 2 | dagger, chest, backpack, clock | Construction, missing details, alignment, wear and readability |
| 3 | robot, engine, gothic, helm | Coherent mechanisms, repetition, openings and architectural structure |
| 4 | hand, head, wolf, humanoid | Landmarks, proportion, silhouette and anatomical continuity |
| 5 | dragon, creature | Limb and wing attachment, articulated silhouette and credible locomotion |

## Build and view the empty audit

Use Python 3.11, Blender 4.5.16 LTS and a clean checkout of the benchmark revision. Commands below assume an activated backend environment and Blender on PATH. Supply the path to its executable with `--blender` if necessary. No models are downloaded. The following commands make no provider requests.

~~~sh
python -m pip install -r backend/requirements.txt
python scripts/check_blender.py --benchmark-smoke --blender blender
python -m unittest discover -s tests -p "test_*.py"
python -m research.modeling report
~~~

Open `dist/modeling-benchmark/index.html` in a browser. Each task starts with **Not run**. Calibration runs use a separate disposable directory. The test reopens its own editable mesh, checks real UV and material data, checks that six rendered images are distinct, and tests that a zero budget can deny a task before network inference. None enter the benchmark archive.

## Configure one genuine model

Use a model that accepts system and user messages via Chat Completions, JSON object mode, a 4,096-token completion cap and provider-reported input/output usage. The planner requires model competence at decomposition, mapping world-space dimensions and axes into relative part positions, valid typed actions and adapting to inspector feedback. The vision arm also requires image inputs over the same endpoint. Ask the critic to localize defects to a view and part. Test artistic criticism against independent artists and spatial claims against Blender measurements.

A practical first candidate is the pinned GPT-5.4 mini snapshot for cost-controlled iteration. A second candidate is GPT-5.4 for a matched higher-cost planning and visual reasoning comparison. Both support image input and the endpoint used here. Agama has no measured evidence that either wins. Keep the endpoint and model version fixed within an arm. Use the provider's standard uncached input and output rates for that model and deployment, including applicable surcharges. The service reserves conservatively and may decline expensive models under its follow-up limit. [GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini) · [GPT-5.4](https://developers.openai.com/api/docs/models/gpt-5.4) · [Pricing](https://developers.openai.com/api/docs/pricing)

PowerShell 7, for the server-side shell:

~~~powershell
$env:AGAMA_PROVIDER = "openai"
$env:AGAMA_MODEL = "gpt-5.4-mini-2026-03-17"
$env:OPENAI_API_KEY = Read-Host "Provider key" -MaskInput
$env:AGAMA_INPUT_USD_PER_M = Read-Host "Verified USD per million input tokens"
$env:AGAMA_OUTPUT_USD_PER_M = Read-Host "Verified USD per million output tokens"
~~~

Alternatively set `AGAMA_PROVIDER=compatible`, `AGAMA_MODEL` to the actual loaded model ID, `AGAMA_BASE_URL` to its API root including `/v1`, and `AGAMA_PROVIDER_KEY` on the server for an authenticated endpoint. For an already running, genuinely local inference engine, loopback HTTP on 127.0.0.1 or ::1 is supported. Set both rates to zero **only** for known zero-priced inference. A local forwarding proxy connected to paid inference must use the upstream rates and an approved budget. The operator is responsible for identifying the backend behind a compatible endpoint. Set an account-side budget where available. Configure the endpoint privately and keep keys out of Blender and Git.

## Run and compare

Agree on the number of tasks, arms, repetitions and total maximum spend with the owner first. Each invocation starts one fresh Blender profile, one task, one loopback service and one append-only run directory. The ceiling covers the token-price estimate using the configured rates. Provider billing adjustments, cached tokens, unknown charges after interrupted requests and currency conversion need independent reconciliation. There is no automatic paid batch or retry of a benchmark trial.

~~~powershell
$cap = Read-Host "Approved estimated USD for this one run (maximum 0.20)"
python -m research.modeling run mug --category vessel --cap-usd $cap --blender blender
~~~

The default uses actual server AI, repair enabled, vision off and memory off. The normal v2 validators, including the request review at finish, remain active. In a separately budgeted invocation, change **one** factor:

| Comparison | Controlled change |
|---|---|
| Vision | Add `--vision`. Explicitly sends the first successful checkpoint's diagnostic images to the configured model. The saved six final evidence images remain local. Verify a vision reply and retained review. |
| Correction | Add `--no-repair`. The benchmark intercepts a server-counted corrective batch before Blender applies it, retaining the last checkpoint. A veto can end the task early. This measures the contribution of explicit corrective execution; implicit improvement during ordinary detailing is still possible. |
| Memory | Add `--memory` with the same `--category`. Set `AGAMA_BENCHMARK_DATABASE_URL` to an isolated, migrated benchmark PostgreSQL database preseeded with reviewed, disjoint, consented strategies for owner `benchmark` and this model/category. Freeze the backup and record its checksum for each campaign. The runner disables capture. Zero sources cannot establish a retrieval benefit. [Memory setup](experience-memory.md) |
| Model | Change only the model snapshot and its verified tariff. Preserve prompt, budget, package, source, Blender and other settings. Record the model version returned by the server. |

Use mug and engine first to cover hollow forms and mechanical layout. Reverse run order across replicates, use at least three trials per condition for an initial exploratory comparison, and keep failures in the denominator. Only allocate these runs after estimating the maximum campaign spend. Compare per-task extent error, failed criteria, calls, retained repairs, time, cost and independent scores, including disagreement. The report places available outputs side by side and identifies single-factor pairs with actual geometry and observed treatment. Runs with early failure or no surface still count as attempts. One attractive result or one pair establishes no general improvement.

## Artifacts and interpretation

| File inside `dist/modeling-benchmark/runs/<id>/` | Contents |
|---|---|
| run.json | Prompt catalog/version, exact checkout, ZIP digest, condition, rate, time, engine version when available, returned model IDs, evidence hashes and terminal status |
| asset.blend | Editable checkpoint and standard diagnostic studio. A failed empty scene is labeled accordingly. Open or append the saved scene in Blender. |
| final.png, clay.png, wire.png | Studio image with original surface, clay override, triangulated diagnostic wire. The saved mesh preserves its base polygons. |
| front.png, side.png, top.png | Fixed-axis orthographic projections scaled to the retained object's world bounds. Hero and diagnostics use CPU Cycles, 512 × 512, eight samples. |
| technical.json | Dimensions and extent verdict, evaluated mesh counts and integrity, quad/n-gon counts, per-object UV triangle overlap and reference density at 1024 px, connected Principled image channels, editability, stages, corrections, status, model critique and elapsed generation time excluding evidence rendering |
| operations.json | Decisions delivered to Blender, parameters, observations, errors and vetoes. The backend trace counts schema rejections that never reached Blender. |
| provider.jsonl | Logical model calls, HTTP attempts including retries, reply metadata and validation failures. Request bodies, keys and reference images are omitted. |
| review-*.json, billing.json | Independent human assessments and optional reconciled actual charge |

Texture connections only establish presence, and UV checks operate per object without cross-object atlas or stacking policy. For a game review, inspect atlas intent, density, PBR inputs, scale, triangle budget and export/reimport in the appropriate engine. For render review, inspect highlights, camera, light, style and silhouette at final size. Record uncertainty when evidence is missing. The universal technical report does not certify workflow readiness. Comparison images use the same external studio for all objects; its lighting is not an agent accomplishment.

The trace distinguishes a rejected planner decision, failed Blender batch, interrupted provider request and terminal failure. The same incident can appear in several categories. Accepted corrections must be distinguished from proposed repairs and rollbacks in `audits`. Token aggregates and cost estimates stay unknown when an in-flight call is unresolved. To record a known **actual** charge, reconcile an attributable provider receipt to this exact trial. Only its digest is retained. For example:

~~~sh
python -m research.modeling reconcile dist/modeling-benchmark/runs/RUN_ID --actual-usd AMOUNT --receipt PRIVATE_RECEIPT
python -m research.modeling report
~~~

## Independent artist evaluation

Give an independent 3D artist the brief, evidence files and detached review form. Blind model/condition labels and randomize anonymous presentation order before review. Ask the artist to inspect the BLEND and reference each judgment to a view, part or measurement. Use verdicts `pass`, `fail` or `uncertain` on both task-specific checklists, request fit, workflow fitness and topology/editability. Rate silhouette, proportions, spatial coherence, detail, material realism and render quality on 1–5 (1 severely deficient, 3 plausible blockout with visible defects, 5 consistently meets the stated brief at presentation scale). Record specific evidence and limitations. Multiple artists can submit separate assessments.

~~~sh
python -m research.modeling review dist/modeling-benchmark/runs/RUN_ID > artist.json
python -m research.modeling review dist/modeling-benchmark/runs/RUN_ID --submit artist.json
python -m research.modeling report
~~~

Use UTF-8 for the review form. The tool binds the assessment to the run, suite and BLEND digest and checks evidence integrity. Independence is an attestation; it requires a real reviewer. No artist review or paid run is bundled with this protocol.
