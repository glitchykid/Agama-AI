# Private beta operator guide

The pilot build is for a supervised, invitation-only evaluation of editable static props. The reference host uses a single process on numeric loopback. No public deployment, tester recruitment or live payment processing is part of this build.

## Start a cohort

Use a dedicated PostgreSQL database and the account service environment in [Accounts](accounts.md). Use the same persistent account secret and ordinary database role across restarts. Use test SMTP until the owner approves actual mail delivery. Start with the demo provider and sandbox billing.

```sh
python -m pip install --only-binary=:all: -r backend/requirements.txt
python -m backend.experience
python -m backend.accounts migrate --noinput
python -m backend.accounts setup_devices
python -m backend --beta --port 8765
```

In a second operator terminal using the same database, set the approved seat limit. A new database has zero seats. The following example permits two concurrent reservations or memberships.

```sh
python -m backend.accounts beta_seats capacity 2
python -m backend.accounts beta_seats issue participant@example.invalid
python -m backend.accounts beta_seats revoke <numeric-seat-id>
```

Deliver the one-time code privately to the intended recipient. Keep the seat ID for revocation. The code is valid for 48 hours and is bound to the email address. The database stores its digest and a keyed address fingerprint. Issuance and redemption lock the cohort in PostgreSQL. Revocation or account deletion frees a seat. An existing verified account can redeem a new invitation at `/account/beta/join/` on the pilot host. A previously revoked device must pair again. Avoid sharing invite output, backups or free-text feedback in tickets or CI.

Participants open the local `/account/signup/` page, enter the invitation, verify their email, then connect Blender through the browser. See [account and device instructions](accounts.md). The operator can supervise a private workstation or a remote desktop on an access-controlled network. A shared remote service still needs an approved transport, identity and network deployment, mail delivery tests, TLS review and an unattended recovery drill. Keep the application bound to loopback. Use one worker for this design. Several workers would multiply process-local limits and compete to recover each other's tasks.

## Feedback, diagnostics and monitoring

In **Workspace → Beta feedback and diagnostics**, the participant can submit a category, a 1–5 rating and an optional message (500 characters). Up to 30 feedback entries per seat are retained before pruning. Only the operator can read messages. Treat volunteered text as confidential.

Diagnostics are off by default. With consent, terminal jobs can record a fixed failure category, number of repairs and an available request-fit verdict. Restart recovery records an interrupted worker. Users can also report an unexpected Blender, extension helper or render worker exit by selecting a category. No crash dumps, stack traces, filenames, prompts, screenshots, references or geometry are collected by diagnostics. These are account-linked records. Disabling consent deletes the samples; revoking the seat removes its feedback and samples. Billing and job history have their own purposes and lifecycle. Native crashes cannot be counted automatically when a participant's Blender process disappears.

```sh
python -m backend.accounts beta_report
python -m backend.accounts beta_report --feedback
python -m backend.accounts beta_report --prune
```

Run the first command after each pilot session. Run the prune command daily to remove expired invitations and feedback/diagnostics older than 30 days. Provision the schedule and confirm that it runs before retaining participant data. A database error returns a failing command. Check process availability separately by requesting the local `/account/login/` endpoint and expecting HTTP 200. The report gives the last 30 days of job outcomes, mean/maximum job duration, repair counts, verdict coverage and ratings. Provider expenditure and unmeasured calls are separately labeled lifetime values. Review pending inference records in the restricted [billing report](billing.md). A missing verdict or unknown cost must not be counted as a success or zero cost. The read-only support dashboard exposes aggregate job states and elapsed time.

There are two concurrent job slots and six starts per minute across planning modes on the host. The HTTP layer has additional request limits. Inspect repeated limits before increasing capacity. A transient database failure during terminal accounting is retried by the running worker. After process loss, open jobs become interrupted and credit holds are settled or flagged for review. Resume modeling from a saved Blender checkpoint with a new job. A request that was already sent to an AI provider may incur a charge even if the process stops.

## Backup, restore and updates

Assign the backup operator access to every tenant necessary for a complete dump including tables with forced row-level security. Keep this privilege separate from the application role. Use an access-restricted encrypted volume and a private libpq password file or service. Use the matching PostgreSQL client tools, set `PGHOST`, `PGPORT`, `PGUSER` and `PGDATABASE` for the source, and specify a fresh output file. Protect Windows directory ACLs. A custom-format archive is not encrypted by PostgreSQL.

```sh
python scripts/beta_backup.py --pg-bin <postgres-bin> backup <private-archive>
python scripts/beta_backup.py --pg-bin <postgres-bin> restore <private-archive> --new-database agama_drill --owner agama
```

Point libpq at the recovery cluster before restoring. Provision the original role names and required extensions there. The utility creates a new database, retains original object ownership and policies, and restores in one transaction. An existing database name or archive filename is refused. After a failed restore the unused target database may remain. Restore only trusted operator-created archives. Securely back up roles, service configuration and signing secrets separately. Test the restored service offline before any cutover. Verify tenant separation, account erasures, current consent, revoked access and billing reconciliation against changes since the backup. Rotate or invalidate restored sessions and invitations before reopening the service. An offsite copy, key recovery, deletion register and owner-approved retention period are operational launch gates. [PostgreSQL backup documentation](https://www.postgresql.org/docs/current/app-pgdump.html)

Back up before migrations. Inspect `python -m backend.accounts migrate --plan`, apply `migrate --noinput`, then run `migrate --check`. For extension updates, save the scene, keep the previous ZIP, close active jobs and use Blender **Install from Disk**. Reopen the scene and verify materials and editable mesh data. The automated update test builds the previous version from its exact Git commit in a temporary profile. No live user profile is touched.

## Reproduce the audit and benchmark

From a full checkout, with Python 3.11+, Blender 4.5.16 LTS and PostgreSQL client/server tools installed:

```sh
python -m unittest discover -s tests -p 'test_*.py' -v
python scripts/check_memory.py --beta --pg-bin <postgres-bin>
python scripts/check_memory.py --accounts --billing --pg-bin <postgres-bin> --blender <blender>
python scripts/check_blender.py --upgrade --agent brief --blender <blender>
python scripts/audit_dependencies.py
```

The beta database suite provisions a temporary authenticated cluster. It exercises parallel admission, email-bound signup, device pairing, revocation, CSRF, opt-in and erasure, 12 simultaneous modeling submissions, terminal accounting across transient failure, and isolated backup recovery. The accounts/billing suite separately checks passwords, browser sessions, tenant ownership, unauthorized access, signed sandbox events and credit races. Advisory checking sends only package coordinates from the Python pins and pnpm lockfile to OSV. A database match fails the check and requires triage; an offline check supplies no verdict. Blender itself, OS packages, base images and third-party hosting need their own patch inventory. [OSV API](https://google.github.io/osv.dev/api/)

Benchmark suite v1 uses the [three shared briefs and independent target measurements](../tests/fixtures/agent_prompts.json) and [damaged geometry cases](../tests/fixtures/repair_cases.json). The deterministic suite also includes a [percussion instrument with three independently sized bars](../tests/fixtures/beta_chime.json). It creates the chime, a bridge shelf, a dial stand and an invented desk accessory, then edits one part and checks neighboring objects. It verifies required parts, nonempty editable geometry, finishing modifiers and measured dimensions on actual Blender objects. The per-axis tolerance is the larger of 0.005 Blender units and 4% of the target. Damaged cases cover topology, collisions, missing details, symmetry and rollback of a worse candidate. `dist/beta-benchmark.json` records observed dimensions, triangles, stage sequence, wall time, Blender version and provider mode. The default uses a deterministic dimensional planner. The separate `--agent live` mode uses the natural-language prompts and requires explicit approval of provider, data and spend.

## Audit evidence from December 4, 2026

| Check | Observation on the Windows test workstation |
| --- | --- |
| Extension | Blender 4.5.16 LTS built and installed 0.13.0. Updating an installed 0.12.0 and reopening its saved scene preserved mesh coordinates, faces, material names and positions. A second generation succeeded. |
| Modeling | Shelf 324 triangles in 3.52 s, dial stand 404 in 3.36 s, chime 432 in 3.27 s and folio perch 512 in 3.28 s. All four met their independent dimensions. Three defect fixtures reduced 4, 8 and 2 findings to zero. A visually worse repair was rolled back. Provider mode was deterministic. |
| Access and load | Eight operators raced for one seat; one received it. With 12 concurrent submissions, two ran and ten received HTTP 429. In one local run the slowest admission response took 278 ms. These are controlled pilot-scale measurements. |
| Data and recovery | A pre-migration account and recorded run survived the beta migration. Injected database unavailability did not lose terminal accounting. Dump, restore and verification of both tenants took 4.24 s on a small disposable database. |
| Dependencies | OSV returned advisories for Starlette 0.50.0. Updated to Starlette 1.10.0 and FastAPI 0.165.1. A repeat query covering all 112 locked Python/npm coordinates returned no matches. The test client emits a deprecation notice for its httpx adapter. |
| Account regressions | Verified email, browser recovery, device approval, revocation, account deletion, signed sandbox renewals, concurrent credit spending and the installed Blender account flow passed. |

The installed ZIP and the 0.12.0 to 0.13.0 update also passed on an Apple Silicon macOS runner. [macOS integration log](https://github.com/glitchykid/Agama-AI/actions/runs/47339970525/job/145064984145)

Windows measurements do not establish capacity on other hardware. The CI workflow runs the installed extension and upgrade on Linux and macOS, with additional service, game, render and website checks on Linux. Read the run associated with the candidate commit before distributing it. macOS browser/account support, native crash rates, external SMTP delivery, real provider quality and tester feedback require further evidence.

## Proposed public launch decision

| Gate | Acceptance evidence |
| --- | --- |
| Account and data safety | Zero open critical/high authorization or data-loss issues. All membership, ownership, revocation, CSRF, deletion and credit race tests pass on the proposed deployment. |
| Recovery | Restore a recent encrypted offsite backup on an independent host. Demonstrate RPO ≤24 hours, RTO ≤60 minutes and replay all withdrawals/erasures before reopening. |
| Install and update | Pass fresh install, update, reopen and rollback on every advertised Blender/OS combination, including manual onboarding with a clean user profile. |
| Modeling quality | All deterministic benchmarks and rollback checks pass. Freeze 20 unseen prompts before testing the intended live model. At least 18 meet predeclared, independently checked part/dimension/editability criteria. |
| Reliability and cost | At least 100 real pilot jobs from 10 independent participants over 14 days; ≥95% finish without unexpected failure, zero scene-loss incidents. At least 95% of completed simple jobs finish in 90 seconds. Reconcile every paid call or explicitly close it through operator review within 24 hours. |
| Operations and privacy | Demonstrate overload behavior at the intended deployment concurrency, alert delivery, deletion and incident response. Confirm provider budget, participant disclosure, support ownership, mail delivery, legal and payment review before public use. |

These are proposed release thresholds. Synthetic account activity and deterministic modeling runs do not count toward participant or live-model evidence. Release approval belongs to the project owner.
