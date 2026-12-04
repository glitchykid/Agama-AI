# Operating the 1.0.0 release candidate

**Scope.** These instructions cover the private, single-worker deployment and the decision to promote or withdraw the candidate. The supported entry point is a supervised workstation with Blender, its browser and the service on numeric loopback. The public commercial service requires a different, reviewed transport and hosting configuration. The [release audit](release-audit.md) lists its open gates.

## Receive, install and update

1. Obtain the installer and checksum from the approved operator. Compare the checksum with the record for the reviewed Git revision using an independently trusted channel. SHA-256 identifies bytes; it does not authenticate the distributor. Keep the verified 0.13.0 installer and a separate copy of the user's original scene.
2. Close active jobs. In Blender 4.5.16 LTS choose **Edit → Preferences → Get Extensions → Install from Disk**, select the RC ZIP and enable **Agama AI**. Use the same path for manual update. Open a copy of the scene, choose Object Mode, press **N → Agama AI**, then try **Offline demo → Generate**. Confirm a new collection, editable meshes and Undo. Compare the pre-existing geometry and materials.
3. To use hosted-planning features on the private workstation, follow the [verified account/device flow](accounts.md). Review each prompt, geometry-sharing and image-sharing option. The deterministic brief and server demo run without external AI. Real model calls require approved credentials held by the server and a spending budget. Use the [game](game-ready.md) and [presentation](render-ready.md) guides for export and rendering.
4. To withdraw the RC, cancel jobs, save a separate scene copy, install the approved previous ZIP and reopen the copy. Verify the Blender panel, meshes, materials and an offline generation. Preserve the original file for recovery. There is no unattended update feed in this candidate.

From the repository root, verify the locally built artifact on either platform:

```sh
python scripts/release_receipt.py
```

An operator outside the checkout can use `Get-FileHash -Algorithm SHA256 <zip>` in PowerShell, `sha256sum <zip>` on Linux or `shasum -a 256 <zip>` on macOS. The [pinned checksum](../release/agama_ai-1.0.0-rc.1.zip.sha256) names the installer.

## Build and qualify a candidate

Use a full, clean checkout of the proposed commit, including the 0.13.0 history. Use Python 3.11+, the pinned Python requirements, Node 24, the pnpm version in the web manifest and a verified Blender 4.5.16 binary. Use a dedicated PostgreSQL installation for disposable tests. From the repository root:

```sh
python -m pip install --only-binary=:all: -r backend/requirements.txt
python -m pip check
python scripts/review_licenses.py
python scripts/audit_dependencies.py
python -m unittest discover -s tests -p "test_*.py" -v
python scripts/check_blender.py --blender <blender> --upgrade --planner demo --agent brief --game --render
python scripts/check_memory.py --accounts --billing --pg-bin <postgres-bin> --blender <blender>
python scripts/check_memory.py --beta --pg-bin <postgres-bin>
python scripts/release_receipt.py
```

The Windows windowed acceptance command additionally uses `--ui`; use `--eevee` with `--render` on a machine with working graphics. CI also runs the isolated Linux skill worker and [website checks](../web/README.md), including legal route exclusions. Inspect each job for the exact SHA being considered. The CI workflow has read-only repository access and contains no publishing or deployment step.

The checked installer, adjacent checksum and JSON receipt are in `dist/`. The archive includes the extension Python source and GPL license. For a *new* candidate, change the prerelease identifier, build an intermediate ZIP using Blender, run `python scripts/release_package.py <intermediate-zip>`, review the changed source/inventory, then commit the reviewed checksum. Rebuild and install the final bytes through the test command above. Keep every distributed candidate immutable. Retain source, checksums and audit records alongside any approved distribution. Packaging never adds user files, credentials, backend code, a model or private legal drafts.

## Rehearse a private deployment

1. Use a new isolated staging database with an ordinary application login, disposable mail delivery and `AGAMA_PROVIDER=demo`. Keep the database credential and persistent account secret outside source, the extension and logs. Prepare the [account environment](accounts.md) and the same application role names for recovery. Stage the previous and candidate source revisions in separate directories with pinned dependencies. Never start two recovery workers against one database at once.
2. Save a pre-change backup on access-restricted encrypted storage. Record the source commit, installer digest, current time, schema migration state, unsettled calls, active holds and applicable erasure/withdrawal records in private operator records. Keep database roles, keys, mail configuration and application secrets in a separate protected recovery set.
3. Preview migrations, initialize the idempotent experience schema, apply migrations, then verify the expected schema and device client. The RC introduces no migration beyond 0.13.0. On a populated service, quiesce writes and stop the old worker **before** modifying schema or starting the replacement. Preserve its checkout and backup.

```sh
python -m backend.accounts showmigrations
python -m backend.accounts migrate --plan
python -m backend.experience
python -m backend.accounts migrate --noinput
python -m backend.accounts migrate --check
python -m backend.accounts setup_devices
python -m backend --beta --port 8765
```

4. Check `GET /account/login/` on `http://127.0.0.1:8765` for HTTP 200 and a CSRF form. An unauthenticated `GET /v1/jobs/drill` must return 401. Confirm signup requires an invitation. With a synthetic account, verify a browser-approved Blender connection, demo generation, the private job history, opt-out, token revocation and sandbox billing. Serve the optional account-enabled website only from its reviewed static export. Verify that the two legal drafts are absent from routes, sitemap and build outputs.
5. Compare errors, durations, acceptance results and unresolved costs against the [beta thresholds](private-beta.md#proposed-public-launch-decision). Keep checkout in its sandbox. The staging rehearsal does not enable provider credentials, public access, payments, DNS or a release tag.

## Backup, recovery and rollback

Use the [database backup procedure](private-beta.md#backup-restore-and-updates). Supply the source database through private libpq configuration. The backup operator must be able to read every tenant, including forced-RLS tables. The application role should retain its normal scoped permissions.

```sh
python scripts/beta_backup.py --pg-bin <postgres-bin> backup <new-private-archive>
python scripts/beta_backup.py --pg-bin <postgres-bin> restore <trusted-archive> --new-database agama_rc_drill --owner agama
```

Restore to a fresh database on the recovery host. Keep ingress, email delivery, real model calls and billing webhooks closed. Point the staged application at that database and retain original role ownership. Verify migration state, tenant separation, account deletion/consent history, token invalidation, subscription state, balance and unresolved provider calls. Reapply every erasure, membership revocation and consent withdrawal since backup time. Invalidate restored browser sessions, outstanding device grants and live access tokens before reopening. Require a new device pairing. Record backup age (RPO), time to verified service (RTO), the verifier and any discrepancies. An encrypted copy on a second host and access to its keys must be exercised separately.

For application rollback with this unchanged schema, drain admissions, wait for bounded active work or cancel it, stop the RC and start the previous verified code against the same durable database. Repeat health, auth and accounting checks. Restore to a *different* database only for data/schema damage. Reconcile all writes since the snapshot before switching the application connection. A destructive migration reversal or overwrite of the current database requires separate approval. The `--beta` drill runs RC → beta → RC against a restored database and verifies a replayed signed sandbox event still has one grant.

## Operator response and public cutover gates

| Signal | Immediate response | Evidence to reopen |
| --- | --- | --- |
| Cross-account visibility, stale access after revocation, unexpected data transmission or scene damage | Stop new admissions, isolate the service and preserve minimal private evidence. Provide the prior extension and saved-scene recovery path. | Reproduce safely in staging, correct the defect and pass the owner-isolation and scene-preservation suites. |
| Worker loss, sustained failures or timeout growth | Quiesce submissions; inspect health and aggregate job states. Restart one worker and review interrupted jobs. | Reconcile holds, verify previously saved assets and run a synthetic task. |
| Unexpected provider cost, unknown token totals or repeated webhooks | Suspend real-model admission. Inspect the restricted cost report and provider receipts. Keep uncertain usage pending. | Ledger, signed provider records and funding periods reconcile without duplicate grants or charges. See [billing operations](billing.md). |
| Excessive latency or frequent HTTP 429 | Keep admission bounds in place. Inspect active jobs, durations and provider latency. | A supervised load rehearsal at forecast demand meets the agreed thresholds. |
| Missing backup, failed restore, failed release hash or leaked secret | Halt rollout and retain the previous version. Rotate affected credentials through the operator's private process. | Fresh verified backup and independent restore, or independently verified replacement artifact and credentials. |

Run `python -m backend.accounts beta_report` for aggregate outcomes, duration and costs. Schedule pruning, session cleanup, alerts, backup verification and reconciliation under named owners when provisioning an environment. Escalate participant reports through the private pilot operator; collect no raw prompts, crash dumps or customer models by default.

Public cutover requires owner approval of operator, market, provider, prices and spending limits; real pilot/model evidence; signed-off legal and license reviews; a reviewed HTTPS client/server origin; verified email and secrets rotation; production billing in provider-approved staging; and an independent-host restore with working alerts and on-call ownership. Run Django's `check --deploy --fail-level WARNING` against that actual configuration. The loopback profile intentionally fails public HTTPS checks. Design and test the public host separately before admitting a canary cohort. Promote only after observing agreed metrics, then expand in approved increments. Roll back immediately for data loss, tenant leakage or duplicate charging. No public deployment target is configured here.
