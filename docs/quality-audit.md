# Modeling capability audit · 4 December 2026

**Decision:** retain the integrated development version for supervised evaluation. We found no recorded, independently reviewed example of a real language model taking an unstructured prompt through Agama's agent loop to a finished professional asset. The system does perform actual Blender operations, measurements, bakes and renders. The strongest reproducible evidence concerns those operations.

## Git and integration

The canonical SHA-256 repository advertises `main` as its default. After fetching, we compared the local and remote tips and checked ancestry against the Phase 16 tip. All sixteen pre-audit tips matched their counterparts. Each was already reachable from Phase 16, with zero unique commits on the older side. The numbers below count commits between each tip and Phase 16, not feature counts. Phase 17 starts from `db56cf2d380b9cb24dbb1fd63032576d1b63953f9268a1d0c25ece932b126bed`.

| Phase / branch | Tip | Behind integrated tip | Implemented scope and strongest evidence | Qualification still missing |
|---|---|---:|---|---|
| 01 · main | f0a8d54 | 22 | Installed extension, editable demo dagger, schema, transactions and inspection. Blender tests retain existing objects. | Open-ended generation from this fixture |
| 02 · feat/phase-02-ai-backend | 246e86e | 21 | Versioned FastAPI, OpenAI/compatible chat adapter, bounded calls, isolated Blender client and usage. Protocol and failure tests. | Measured successful real model runs on distinct free-text objects |
| 03 · feat/phase-03-autonomous-modeling | b794000 | 20 | Checkpoints, Blender feedback, targeted edits and bounded planner. Dimensional brief solver exercised in Blender. | Real decomposition, spatial reasoning and recovery on independent prompts |
| 04 · feat/phase-04-visual-intelligence | 6343a74 | 18 | Diagnostic views, optional reference, numeric silhouette comparison and multimodal request path. | Accuracy of a credentialed critic on materials, style and missing parts |
| 05 · feat/phase-05-self-correction | 9499c1c | 16 | Geometry checks, guarded candidate, rollback and repair. Four technical replay cases. | Independent demonstration that semantic or aesthetic corrections improve an asset |
| 06 · codex/phase-06-game-ready | 422c610 | 15 | Static preparation, UV, bakes, LOD, collision and Blender export/reimport. | Asset-specific art direction, deformable topology, native game-engine acceptance |
| 07 · codex/phase-07-render-ready | 8a97e23 | 14 | Editable studio, material presets, camera, turntable and framing refinement. | Real model directing presentation, realism and independent artist acceptance |
| 08 · codex/phase-08-experience-memory | 9df92b2 | 13 | Owner-scoped PostgreSQL retrieval. Two deterministic dimensional comparisons needed three calls instead of four. | Benefit on real language-model tasks |
| 09 · codex/phase-09-skill-evolution | 6db53b2 | 10 | Reviewed declarative sequences, versioning, private publication, rollback, fixture composition. | Generalization to unseen real requests |
| 10 · codex/phase-10-commercial-website | 9b42701 | 9 | English site, browser tests, real Blender fixture imagery, private legal drafts. | A public commercial release or evidence of AI authorship for showcase items |
| 11 · codex/phase-11-accounts-auth | 92e21d2 | 8 | Private accounts, device flow, session/owner isolation, integration tests. | Public hosted operation |
| 12 · codex/phase-12-subscriptions-billing | 831d6ae | 7 | Sandbox provider, concurrent credit reservation, settlement and reconciliation tests. | Live acquirer, actual receipts and margin |
| 13 · codex/phase-13-private-beta | 6375d00 | 5 | Invitations, opt-in diagnostics, controlled load, migrations and recovery drills. | Aggregate independent beta participant outcomes |
| 14 · codex/phase-14-commercial-release | 773e192 | 3 | Internal RC qualification, checksums, upgrade/downgrade and operational rehearsal. | Public security, legal, commercial, recovery and quality gates |
| 15 · codex/phase-15-organic-modeling | 2382859 | 1 | Procedural organic studies, guided meshes, rig, landmark, contour and pose probes. | Free-text anatomical generation, continuous joints and expert review |
| 16 · codex/phase-16-neural-fine-tuning | db56cf2 | 0 | Dataset builder, rights checks, split isolation, paired evaluation, experimental LoRA and shadow rollback. | Sufficient authorized data or a demonstrated learned improvement |

Integration needs one review of the cumulative branch. Preserve the phase tips, fetch and recheck reachability before any proposed merge, and compare the cumulative diff to current main. Review the release blockers and green checks on the exact proposed head. If main diverges, reconcile only on a task branch and rerun the suites. An authorized maintainer can then approve an ordinary protected pull request. Replaying the earlier phase branches would duplicate already integrated work.

## Evidence classes

| Class | What belongs here |
|---|---|
| Confirmed with real AI | A miniature randomly initialized Qwen2 network performed two CPU LoRA updates, preserved frozen base weights and reproduced logits after adapter reload. This validates ML mechanics only. **Zero autonomous modeling capabilities in this class.** |
| Implemented and tested deterministically | Fixed offline dagger, fixed server cube, dimensional assembly solver, checkpointed local repair, diagnostic raster, actual game exports, studio still/turntable and guided organic studies. The last four use real Blender geometry or pixels. Site/account/billing tests exercise software behavior. |
| Partially implemented | v2 planning, one visual checkpoint, bounded geometry corrections, retrieval, reviewed skill composition, local organic and presentation tools. Several capabilities are available only via separate local modes. |
| Unverified | Real planning/vision quality, spatial reasoning, subjective realism, independent artist acceptance, effect of memory/vision/repairs/model choice on the 17 tasks, actual cost per quality level, public beta outcomes. |
| Unimplemented | Live planner tools for arbitrary UV authoring and PBR graphs, continuous branched organic remeshing and production facial articulation. Public commerce and a trained production modeling policy are outside this audit. |

## Measurements and provenance

Windows x64, Blender 4.5.16 LTS, reviewed extension 1.1.0-rc.1. The source code, prior phase reports and integration tests supply different kinds of evidence. In this audit, an isolated calibration mesh produced six distinct Cycles views and reopened with the same eight editable vertices. Four Phase 15 Blender studies were exercised. The runner's landmark error changed from 0.315 to 0.0021 and the glider wing probe from 0 to 15 hits. The Phase 07 fixture's frame extent changed from 0.660 to 0.764. Phase 06 prepared a 636-triangle source with measured LODs of 300 and 194 triangles. These measurements describe specific controlled inputs. Earlier commercial and beta results are documented in the [release audit](release-audit.md). [Organic evidence](organic-modeling.md) · [Self-correction](self-correction.md) · [Phase 16 CI](https://github.com/glitchykid/Agama-AI/actions/runs/47349196423)

Phase 16 completed its experimental infrastructure milestone. Its four replayed cases matched the deterministic first repair sequence in all four, with zero residual technical checks. The current released dataset has **0 train, 0 validation, 0 test** rows. The experiment returned `insufficient_data` and charged zero cents. There is no trained production adapter or measured modeling benefit. [Reproduction and dataset governance](neural-fine-tuning.md)

## Professional benchmark status

| Level | Briefs | Real generation attempts | Independent reviews |
|---|---:|---:|---:|
| Simple props | 3 | 0 | 0 |
| Detailed props | 4 | 0 | 0 |
| Advanced hard surface | 4 | 0 | 0 |
| Organic | 4 | 0 | 0 |
| Complex creatures | 2 | 0 | 0 |

No provider key, configured local inference endpoint or approved paid budget was available for this audit. No catalog prompt or image was submitted. Actual benchmark expenditure in this audit was zero. Per-object costs, scores, success rate and matched comparisons have no observations. No benchmark BLEND or benchmark render exists for these tasks. Existing models in `dist/` are historical fixtures or calibration outputs. The new report keeps them outside its run archive. [Benchmark and setup](modeling-benchmark.md) · [Evidence-driven priorities](quality-roadmap.md)
