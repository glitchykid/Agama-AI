# Private skill evolution

A skill is a versioned recipe for a newly created part. Discovery scans measured, successful tool batches from two distinct owner-reviewed tasks with separate skill consent. It finds matching adjacent sequences of two to four operations within one batch and one part. Each sequence starts with a cube or cylinder. Supported successors are absolute transform, inset, extrude and bevel. Part IDs and operation arguments become typed input slots. The primitive shape and tool order define the recipe. Coordinates, meshes, source names and prompts are absent from the recipe.

## From experience to a published revision

Set up the [private PostgreSQL library](experience-memory.md), install the current backend requirements and run the migration again with `python -m backend.experience`. Existing records start with skill discovery disabled. Each owner rates their completed tasks in Blender and separately grants or withdraws use for skill discovery through the paired client.

```sh
python -m backend.memory_client list
python -m backend.memory_client allow-skills TASK_ID
python -m backend.memory_client revoke-skills TASK_ID
```

Grant at least two passing tasks in the same category and planning context. The developer runs the following commands from the repository root on the private backend. Replace OWNER, REVISION, NEW_REVISION and REVIEWER with the actual values. The reviewer string identifies the operator in the private audit. Access to these actions requires the operator's database credentials. The modeling agent has no publication endpoint.

```sh
python -m backend.skill_registry --owner OWNER discover
python -m backend.skill_registry --owner OWNER list
python -m backend.skill_registry --owner OWNER evaluate REVISION --blender /opt/blender-4.5/blender
python -m backend.skill_registry --owner OWNER list
python -m backend.skill_registry --owner OWNER publish REVISION --reviewer REVIEWER
python -m backend.skill_registry --owner OWNER optimize REVISION
python -m backend.skill_registry --owner OWNER evaluate NEW_REVISION --blender /opt/blender-4.5/blender
python -m backend.skill_registry --owner OWNER publish NEW_REVISION --reviewer REVIEWER
python -m backend.skill_registry --owner OWNER rollback NEW_REVISION --reviewer REVIEWER
```

Review the recipe, source task IDs, measured comparisons and review history in the list before publishing. Use the experience client to export individual source records for inspection. Granting consent or submitting a qualifying rating through the API automatically runs discovery. The operator can also repeat the scan idempotently. Revision 1 preserves the mined sequence. An optimized revision can remove an identity assignment on a freshly created primitive or an immediately superseded absolute transform. Both preserve the same parameter interface. Failed reevaluation invalidates a previous pass. Promotion checks the exact recipe, runtime fingerprint and active baseline in one transaction. Rollback restores the previously approved version, or removes the family from the catalog after its first publication. A rolled-back revision stays in the audit.

Enable **Use my reviewed strategies and published skills** in a new Autonomous AI or Dimensional brief task and select the matching category. The agent receives at most twelve approved recipes for this owner and planning context. Free-text planning can invoke and combine any offered recipe. The dimensional solver selects compatible create-and-transform skills for its named parts. Each call binds a fresh part ID and current-task parameters. The server checks the slots and expands the batch, then both server and extension run their ordinary tool, ownership, geometry and resource checks. The Blender tool registry remains fixed. The archived task records each issued skill revision, part and checkpoint alongside actual execution feedback.

## Isolated experiments

Evaluation requires Linux, util-linux (`prlimit`), bubblewrap and a dedicated portable Blender 4.5 LTS directory. Install these on a developer-operated worker. Place the Blender directory under a read-only runtime path accessible to the worker UID (65534), such as /opt/blender-4.5. Use an environment that permits bubblewrap to create user, mount, PID and network namespaces. On a dedicated CI runner with restricted unprivileged namespaces, the workflow explicitly uses `AGAMA_LAB_SUDO=1` for the namespace launcher. Do not grant a shared service account general sudo access. On systems without the isolated worker, candidates stay private and unpublished. Ordinary Blender clients do not require these tools.

The worker receives bounded JSON through stdin. Runtime libraries, the Blender distribution and the reviewed probe are read-only. Scratch storage is temporary. The process runs with a non-root identity, cleared credentials, dropped capabilities, no external network and bounded CPU time, address space, output file size and wall time. The worker checks its own isolation before reporting measurements. Only the fixed modeling tool implementations are executable. [Bubblewrap isolation model](https://github.com/containers/bubblewrap)

Each candidate runs three synthetic parameter sets, including identity, offset, rotation, non-uniform scales and a second part. For each case the lab executes explicit reference commands, the prior revision and the candidate in separate job collections. It compares base and evaluated world-space vertex coordinates rounded to six decimal places, face connectivity, triangle counts and mesh integrity. A replacement must preserve these results without increasing command count on any case. An optimization must also reduce commands on at least one case. These checks cover the selected parameter sets. Other parameters and artistic quality still depend on the task's normal quality checks.

## Reproduce the acceptance test

```sh
python -m unittest discover -s tests -p 'test_*.py' -v
python scripts/check_memory.py --skills --pg-bin /path/to/postgresql/bin --blender /opt/blender-4.5/blender
```

The Linux suite starts a disposable database, builds source evidence with the installed extension, grants two tasks, discovers two shape-specific recipes, evaluates them, injects a displaced part, rejects the regression, publishes passing revisions and rolls one back. A new gauge pedestal then uses both approved skills in Blender. The suite writes `dist/skill-comparison.json` and `dist/skill-assembly.json`. Unit tests use a provider double for the cloud adapter. Paid-model selection accuracy remains unmeasured.

Each recipe is private to its owner. Revoking source consent, deleting a source or rating it below four removes dependent candidates and published versions. Active task versions are selected at submission. Operator rollback affects subsequent tasks. Cancel an existing task to stop an issued plan. Consent revocation through the API also invalidates affected tasks in the current server process. Local geometry already created stays editable. No global sharing, code synthesis, dependency installation or neural weight updates take place.
