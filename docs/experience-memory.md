# Private modeling experience

Experience Memory is an optional PostgreSQL library for **Dimensional brief** and **Autonomous AI**. A user can save a task, consult previously reviewed strategies, or do both. Each choice applies to one submission. The Blender extension needs no database driver. Existing modes run with memory disabled when the server has no configured database.

## Configure a private library

Use an existing local PostgreSQL installation. From a PostgreSQL administrator's terminal, create a dedicated ordinary login and database. These commands prompt for the new role's password. Keep the database bound to loopback for development and require password authentication.

```sh
createuser --pwprompt --no-superuser --no-createdb --no-createrole agama_service
createdb --owner=agama_service agama_memory
```

Install the backend requirements. In its environment set `AGAMA_DATABASE_URL` to the connection string for this database, `AGAMA_MEMORY_OWNER` to a stable private owner ID and `AGAMA_DEV_TOKEN` to that owner's random pairing credential. For example, the connection string has the form `postgresql://agama_service@127.0.0.1:5432/agama_memory` with the password supplied by libpq's password file. The database login must have permission to create tables in this database. The store rejects superuser and BYPASSRLS roles.

```sh
python -m pip install -r backend/requirements.txt
python -m backend.experience
python -m backend
```

The schema command is repeatable. The server accepts authenticated loopback traffic only. To pair another local user, the administrator can set `AGAMA_EXTRA_PAIRINGS` to a JSON object mapping distinct stable owner IDs to individually generated tokens, and restart the server. Owner IDs use lowercase letters, digits, underscores or hyphens, start with a letter and are at most 48 characters. Generate tokens with `python -c "import secrets; print(secrets.token_hex(32))"`. Distribute each token only to its owner. Rotate a credential by changing its value while preserving the owner ID. Never reassign an owner's ID to another person. Database and upstream credentials belong exclusively in the server environment.

## Record, review and reuse

1. In the Blender sidebar choose **Dimensional brief** or **Autonomous AI**. Pair the server. Enable **Save this task to private memory**, choose a task category, enter a modeling request and generate.
2. Inspect the actual model and its quality report. Enter a score from 1 to 5 and click **Rate private experience**. A score of 4 or 5 permits reuse only when technical and review gates also pass. Unrated, failed, cancelled, incomplete and disputed results cannot supply strategies.
3. For a new request, select the same category and enable **Use my reviewed strategies and published skills**. The panel reports how many were retrieved. A live model receives abstract stages, tool names, resolved defect types and measured primitive scale factors. A dimensional brief uses measured unit extents to size newly requested parts. The current request determines all IDs, positions and dimensions. Every resulting command passes the ordinary tool and checkpoint validators.

The server stores a task ID, category, strategy, issued commands and arguments, technical residuals before and after each executed batch, errors, observed repairs, final measurements, available visual findings, request assessment, rating, estimated cost, tokens, elapsed time and tool/provider versions. An absent visual review or unknown charge remains explicit. Reports may contain user-authored part names, coordinates, vertex arguments or text echoed by a planner. The private archive excludes reference files, raw review images, complete Blender documents and a separate copy of the original prompt. Keep the database and exports appropriately protected.

## Review gates and search

The server admits consented terminal episodes as evidence. Promotion additionally requires a completed detail pass, verified request, satisfied dimensions and quality checks, known usage and no unresolved visual findings in the recorded review. Earlier visual concerns conservatively exclude a record even if later geometry looks acceptable. The owner can revise a rating. A low rating vetoes equivalent approved strategies within the same context. Evaluations supplied by a paired Blender client are local-user evidence, not third-party attestations.

An indexed query filters by authenticated owner, category, create/edit mode, triangle budget, tool contract fingerprint, planner version, configured provider, endpoint and model. Explicit cube/cylinder terms rank matching measured shapes. Up to three distinct strategies reach the planner. This deterministic search and the paired benchmark require no embedding service or neural weight updates. Strategy content is stored once per owner and fingerprint. Each execution retains its own evidence and accounting. Exports include the latest 32 timestamped rating revisions. Ratings use optimistic revisions, and retrying the same rating is idempotent. The service records returned provider model IDs when available. Pin provider model IDs when snapshot compatibility matters.

## Access, export and deletion

The following client prompts for the pairing token or reads `AGAMA_PAIRING_TOKEN`. Run it where the development API is available. `list` returns IDs and revisions. Replace TASK_ID with an ID from that output and use the current revision when changing a rating.

```sh
python -m backend.memory_client list
python -m backend.memory_client export TASK_ID
python -m backend.memory_client rate TASK_ID 5 --revision 1
python -m backend.memory_client delete TASK_ID
python -m backend.memory_client delete-all --confirm private-library
```

The versioned API exposes the same actions at `GET /v1/experience`, `GET /v1/experience/{id}`, `PUT /v1/experience/{id}/rating`, and `DELETE` on the detail or collection. Reviews contain an integer rating and expected revision. The owner comes from the authenticated credential. Composite keys, parameterized owner filters and forced PostgreSQL row-level security protect both evidence and strategies. Deletion also removes unreferenced strategies and invalidates affected in-process memory tasks. It leaves local Blender assets available. Exports already made and separately managed database backups have their own retention lifecycle. The development library retains up to 512 episodes per owner until deleted. There is no global training or cross-user retrieval path. [PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html)

## Reproduce the comparison

Use Python 3.11+, the pinned backend requirements, Blender 4.5 LTS and PostgreSQL server binaries accessible to the current non-root user. The test initializes a separate password-protected cluster on a free loopback port, creates an ordinary database role, checks tenant isolation, then runs a freshly installed extension against a disposable backend. It stops and removes the cluster on exit.

```sh
python scripts/check_memory.py --pg-bin /path/to/postgresql/bin --blender /path/to/blender
```

One rated plinth supplies a strategy. A dial stand and a shelf with mirrored supports each run twice with the same brief, planner, geometry checks and budgets. Only recall changes within each pair, and the order is reversed on the second pair. The existing dimensional solver rounds its initial blockout scales to tenths. Retrieved measurements let it fit unrounded target dimensions earlier. A third run in an unrelated category checks that enabling recall alone gives the baseline result. The test checks actual Blender measurements, equal targets, zero open defects and fewer planning calls and tool batches for each held-out brief. The suite also restarts PostgreSQL and checks that the six episodes and single owner rating survive. Task timing (through model completion, before archival) and token usage are recorded in `dist/memory-comparison.json`. This evaluates the deterministic dimensional planner. The live adapter consumes the same bounded context. Free-text artistic quality, paid inference savings, and generalization to other categories require separate evaluation.

PostgreSQL and Psycopg are server-side components. The binary driver ships native libraries with their own notices. Review their licenses when distributing a backend bundle. [PostgreSQL license](https://www.postgresql.org/about/licence/) · [Psycopg project and licensing](https://pypi.org/project/psycopg/3.3.9/)
