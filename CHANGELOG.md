# Agama AI changelog

## 1.1.0-rc.1 / internal organic modeling study / 2026-12-04

- Introduces a validated agent loft tool and local editable guides for organic assemblies, shaped muscles, faces and wing membranes.
- Adds radial retopology, joint weights, an editable armature and current-pose checks.
- Includes four installed-extension benchmarks with measured baselines and an independently reopenable example scene. [Evidence and limitations](docs/organic-modeling.md)

## 1.0.0-rc.1 · internal commercial release candidate · 2026-12-04

The candidate targets editable static props in Blender 4.5 LTS. It uses the v1 modeling contract and v2 agent contract from the private beta. The ZIP is for controlled evaluation; public distribution and subscription sales await the launch decision.

### Changes since 0.13.0

- Game preparation and presentation rendering now tolerate a concurrent reader of the worker's progress file on Windows. The worker still validates its output and the extension still checks the source scene before publishing a result.
- The build verifies packaged source and license files, normalizes ZIP metadata and checks the installable bytes against a reviewed SHA-256. A local receipt records the source commit. The update rehearsal exercises both the beta scene and a scene saved by the candidate after downgrade.
- The private account host enables issuer identification and refresh-token reuse protection in the OAuth library. Blender continues to receive a short-lived in-memory access token through browser device authorization.
- The restored-database rehearsal replays a sandbox payment event and runs the RC, the last beta and the RC again. There is no new database migration or pricing change in this candidate.
- Added a versioned inventory of third-party license declarations, a release audit and operator instructions for verification, incident response, staged deployment and rollback.

### Capabilities carried forward

The local extension creates editable meshes, applies bounded tool plans, inspects geometry and compares repairs. Game preparation covers static-mesh budgets, UVs, baking, collision, LODs and Blender export round trips. Presentation produces editable studio scenes, stills and turntables. The supervised service supports invited accounts, browser pairing, consent controls, per-owner modeling experience and sandbox credit accounting.

### Known release limitations

Real-user beta acceptance, live-model quality and unit economics, native game-engine acceptance, public HTTPS hosting, offsite recovery, legal clearance and live payment-provider approval remain open. The automatic update channel and a public binary release have not been activated. See the [release decision record](docs/release-audit.md), [operator guide](docs/release-operations.md) and [installation instructions](README.md#build-and-install).

## 0.13.0 · private beta preparation

Introduced invitation-only seats, opt-in diagnostics, private feedback, load and restore tests, a modeling benchmark and installed-extension upgrade checks. The [beta report](docs/private-beta.md) contains automated evidence and proposed thresholds for participant evaluation.

## 0.12.0 · billing sandbox

Introduced test subscriptions, server-side job reservations, a usage ledger, reconciliation and cost reporting. Earlier milestones and their evidence are in the [roadmap](ROADMAP.md).
