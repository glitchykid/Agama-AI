# Neural fine-tuning research protocol v1

## Decision and research question

**Current decision: collect evidence.** The Phase 08 paired dimensional benchmarks already reduced calls from four to three on two assets with private retrieval. The Phase 15 tests corrected silhouette and landmark errors with modeling tools. In Phase 16, Blender 4.5.16 reproduced four technical repair cases. A rule based on the measured defects agreed with the successful first tool sequence on all four. The pedestal, bookends and dense box took one repair each. The sensor assembly took two. All ended with zero outstanding checks. These deterministic tests do not establish a weight-limited failure. [Memory comparison](experience-memory.md) · [Organic geometry measurements](organic-modeling.md)

| Observed limitation | First intervention | Evidence needed to consider weights |
| --- | --- | --- |
| Inaccurate bounds or repeated sizing calls | Deterministic measurement, transforms and retrieval | Residual failures after these controls |
| Missing modeling operation, poor rig or unreliable evaluator | Improve the Blender tool or its measurement | A planner cannot execute a missing operation |
| Unknown request intent or missing asset context | Clarify the brief, revise decomposition or retrieve examples | Repeated failures on well-specified independent briefs |
| Wrong repair sequence for combinations of known defects | Compare deterministic rules, nearest reviewed examples and prompted open model | Repeated, independently verified failures with identical tools, measurements and budgets |

The first experiment predicts the next ordered **tool names** from a sanitized repair checkpoint. The ordinary planner still supplies parameters, the execution engine validates commands, and Blender measures geometry. An advisor can only help this specific decision. Broader artistic quality and open-ended instruction following require different experiments.

## Reproduce the current decision

Run from the project root. CPython 3.11 suffices for the research CLI, apart from the optional ML worker. The existing Blender/agent regression suite uses the normal backend environment.

```sh
python scripts/check_blender.py --agent brief --blender blender
python -m research.tuning audit dist/repair-probes.json
python -m research.tuning build
python -m research.tuning experiment
python -m unittest discover -s tests -p "test_tuning.py" -v
```

The default ledger contains zero released records. The result is `insufficient_data` with zero provider cost. The four replayed tool sequences form a frozen regression suite. Intake removes their measured defect patterns from the learning splits. CI checks the frozen expectations against fresh Blender output. The CLI has no credentials for private accounts, PostgreSQL, hosted inference or cloud provisioning.

## Private intake

An authorized participant or project custodian supplies an existing Phase 08 experience export. Memory capture, positive ratings, skill consent, telemetry and general beta participation do not grant training rights. Obtain a separate purpose-specific grant, verify the source and the rights to train on both the modeled content and any originating provider output. The independent reviewer must reproduce the repair on the source scene and retain the supporting result. Assign one random 64-hex **family** to all derivatives, alternate names and paraphrases of the same asset or recipe. Keep real identities and private scene paths outside the training records.

The vault is operator-controlled and local. Restrict filesystem access to the authorized research operators. The reviewer supplies a JSON with these fields:

| Field | Meaning |
| --- | --- |
| `source`, `rights_receipt`, `replay_receipt` | SHA-256 of the exact export, rights document and independent Blender replay receipt bytes |
| `family`, `purpose` | Stable pseudonymous family and the literal `repair-policy-training-v1` |
| `origin`, `license` | Either `project` / `project-owned`, or `contributor` / `explicit-training-grant` |
| `training_rights_verified`, `separate_opt_in`, `independent_blender_replay`, `human_reviewed` | Explicitly true, based on supporting evidence |

The rights custodian verifies the actual documents and reviewer authority. Hashes bind records to the reviewed bytes. The software cannot determine authorship or whether a human statement is true. Reviews belong in a separate, access-controlled location from incoming evidence.

```sh
python -m research.tuning.intake tuning-vault export.json review.json rights.pdf replay.json
python -m research.tuning --vault tuning-vault --work tuning-work build
```

Between those commands the custodian adds the proposed grant to the `grants` array in `tuning-vault/grants.json` (schema `{"version":1,"grants":[]}`). Staging files alone grants no admission. The builder verifies every referenced digest, version, human review, rating, scope, final observation and checkpoint improvement. It excludes failed or discontinuous traces, missing health checks, unresolved visual findings, unsupported tools, bad parameters and unsuccessful outcomes. Only accepted repair checkpoints supply labels. Eight or fewer reviewed tool names form the answer.

The model sees a category, coarse defect names, severity/count buckets and up to four preceding tool names. Exact coordinates, geometry, prompts, object and task names, object IDs, usage, private comments, images and reviewer identities are omitted. Dataset metadata retains pseudonymous family and content fingerprints in the private workspace. This minimized projection is specific to the experiment; the source vault and linkage records remain confidential.

## Dataset versions and withdrawal

Each immutable dataset ID binds the schema, tool fingerprint, source approvals and canonical split rows. Split membership is a stable hash of the family (65% train, 15% validation, 20% test in expectation). Equivalent projected states are deduplicated. Conflicting labels and equivalent states crossing split boundaries are excluded. Related revisions with inconsistent family labels are rejected. A new source cannot move an existing family to another split. Retrieval during training excludes the example's entire family. Validation and test queries retrieve only from train.

Mark each affected grant `withdrawn: true` before removing its evidence files. Rebuild the inventory and stop any affected worker. Training completion, activation and every shadow invocation check the current vault. A stale deployment refuses inference. Roll back to an eligible predecessor or use `rollback --to-base` to disable every adapter even if the vault is unavailable. Retire affected snapshots, adapters, receipts, copies and backups under the agreed retention terms. Removing a row cannot subtract its influence from previously trained weights. Rebuild and train from authorized sources if a replacement is needed. No customer model or public weight distribution is part of this workflow.

## Worker and budgets

An optional isolated Python environment runs PEFT LoRA over Qwen2.5-0.5B-Instruct. The publisher declares Apache-2.0 for this particular model. Review the pinned upstream revision and notices before importing its weights. PyTorch, Transformers, PEFT and safetensors are research dependencies. They do not ship inside the extension or the service. [Publisher's model card](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct) · [PEFT LoRA documentation](https://huggingface.co/docs/peft/package_reference/lora)

```sh
python -m venv .cache/tuning-venv
# Activate this environment before installing optional worker dependencies.
python -m pip install --only-binary=:all: -r research/tuning/requirements.txt
python -m research.tuning.smoke
```

For the exact tested Windows x64 CPU environment use `research/tuning/windows-cpu.lock` instead. The smoke test constructs a tiny random Qwen2 network offline. It takes two optimizer steps, checks frozen base logits, reloads the adapter and repeats the experiment from the same seed. It uses a temporary directory and synthetic tokens. It yields engineering evidence only.

For an actual experiment place the reviewed local model snapshot in a dedicated directory with `LICENSE`, `config.json`, `tokenizer_config.json`, `tokenizer.json`, `model.safetensors` and any needed tokenizer vocabulary/chat-template or generation config files. The loader verifies the inventory and byte digest, uses local files and safetensors, and does not trust remote model code. Record the upstream commit and license review in the allocation approval.

```sh
python -m research.tuning fingerprint /private/reviewed-qwen
python -m research.tuning --vault tuning-vault --work tuning-work experiment --base /private/reviewed-qwen --order order.json
```

A trusted operator creates the order for exactly one run. Its required fields are `approved: true`, unique random 64-hex `allocation_id`, reviewed `base_digest`, dataset ID in `dataset`, `model: "Qwen/Qwen2.5-0.5B-Instruct"`, `model_license: "Apache-2.0"`, `device` (`cpu` or `cuda`), `environment`, `wall_seconds`, `hourly_usd_cents` and `max_usd_cents`. For local execution use `local` and zero monetary fields. The supervisor consumes the allocation once and stops the worker at its wall-time limit. An interrupted attempt retains its usage receipt and requires a new order. The run records the dependency environment, hyperparameters, source implementation fingerprint, elapsed time and estimated compute charge.

An already allocated private cloud worker can run the same offline commands. Obtain budget and data-location approval first. Specify `allocated`, the inclusive hourly rate, a maximum charge, `external_shutdown_confirmed: true` and `cloud_data_cleared: true`. The worst-case time charge rounded up to a cent must fit the order. Configure provider-side hard termination and cover storage, idle time and transfer in the owner-approved allocation. Stopping a Python process cannot terminate a cloud instance or settle its invoice. Cloud provisioning and uploads are manual and were not exercised in this phase.

## Comparison and controlled deployment

1. Require at least 24 train, 8 validation and 16 **fresh** test families after filtering. These are pilot minimums, not proof of statistical power. Freeze the family assignments, task rubric, compute cap and seed before examining results.
2. On validation compare deterministic rules, nearest reviewed sequence, the base model prompted without suggestions, and the same base with rules and retrieval in its prompt. Stop before training if the strongest available control exceeds 90% family-balanced exact agreement or has fewer than two failing families.
3. Train only the query/value LoRA adapters with rank 8, alpha 16, two epochs, seed 1649, deterministic algorithms, and assistant-completion-only loss. Freeze the base. Use the same assisted prompt, retrieval and greedy decoding for the paired base and adapted arms. Each answer is validated against the tool-name allowlist. Capture the actual software versions and immutable dataset/model digests. Hardware can affect floating-point results.
4. Require a validation gain of at least five percentage points over each control, zero malformed recommendations and successful selection on all four fixed technical regression cases before sealing the adapter. Claim test families once in the registry transaction. A new model needs fresh test families. On the identical test cohort compare family-balanced gain, a one-sided paired sign test (`p <= 0.05`), output validity and category regressions. A positive result requires the gain over **every** control with zero invalid candidates and no category decline. Sequences with other valid solutions can score as misses. This benchmark measures agreement with successful recorded repairs.
5. Independently replay the strongest validation control and candidate on the original held-out Blender assets. Give the reviewer `runs/RUN/replay-pairs.json` and retain the A/B key separately. Use the same initial scene, task, parameter resolver, validators, reference, time and cost caps for both arms. Apply ordinary command validation, scope and rollback. Inspect the actual result and collect each arm's accepted flag, open checks and planner calls. Include the existing Phase 03/05 regression suites before approving an adapter. The shadow advisor itself never executes model suggestions.
6. The registry requires an explicit approval, complete blinded measurements, no new failed models or increased outstanding checks, at least five improved families, and a gain of at least five points in completion or 0.25 saved calls per family. Bundle the results as described below. Training completion only records a candidate. An approval changes a private shadow pointer. Production routing and external publication remain separate owner decisions.

### Replay receipt and CLI

Each result record has `id`, `A`, `B`, `receipt`. For each arm use `{"accepted":true,"open_checks":0,"calls":2}` with the observed values. The file `receipts/<sha256>` contains reviewer evidence JSON with `case` (canonical digest of the worksheet entry), both arm measurements, `matched_scene_and_budget: true` and `independent_review: true`. Retain the underlying Blender measurements with the reviewer. The receipt digest is SHA-256 over its exact bytes.

Place the array of all result records next to `approval.json` in a file named by its canonical digest. The approval contains `model`, `dataset`, `target: "private-shadow"`, `operator_approved: true`, `independent_regression_review: true` and `results_digest`. Canonical digests use SHA-256 of UTF-8 JSON with sorted keys, ASCII escaping, compact separators and no newline (`research.tuning.dataset.digest`).

```sh
python -m research.tuning --work tuning-work list
python -m research.tuning --vault tuning-vault --work tuning-work activate MODEL_ID approval.json
python -m research.tuning --vault tuning-vault --work tuning-work shadow BASE_DIR BASE_DIGEST measurements.json
python -m research.tuning --vault tuning-vault --work tuning-work rollback
```

The shadow input is the dataset's `input` object, for example `{"category":"display","defects":[["loose_vertices","small",1]],"previous":[]}`. The command returns advice only. A local SQLite registry serializes promotions and rollbacks. Retain one registry and its audit history across experiments so spent test families and allocations stay spent. The dataset and artifact must remain eligible for an older version to be restored. Anyone with write access to the trusted operator host could tamper with its records; this single-operator lab is not a public multitenant deployment.

## Evidence still needed

No consented corpus or licensed production checkpoint was supplied for a quality trial. Record failing real tasks after improving prompts, tools and retrieval; collect separately authorized independent replays of successful corrections; screen for multiple valid strategies and for underrepresented categories. Size the eventual held-out cohort from the measured paired failure rate. The decision to fund training stays open until non-weight controls leave a repeatable gap.
