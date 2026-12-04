# Development planning server

The FastAPI process runs on the same machine as Blender. It accepts a prompt, gives the configured provider the v1 tool reference and optional Scene Inspector measurements, validates the returned plan and makes it available to the extension. The server requires Python 3.11+ and has no Blender dependency. Start it from the repository root.

Use the account-enabled host for registration, browser device authorization and private job history. [Account setup](../docs/accounts.md)

## Set up the environment

```sh
python -m venv .venv
```

Activate the environment with `.venv\Scripts\Activate.ps1` in PowerShell or `. .venv/bin/activate` in a POSIX shell. Install the pinned server dependencies.

```sh
python -m pip install -r backend/requirements.txt
```

## Private experience storage

Configure PostgreSQL, a stable owner ID and individual pairing credentials to enable persistent private memory. Use the regular pairing flow below for jobs without memory. [Schema setup, records and erasure](../docs/experience-memory.md)

## Pair a local Blender session

Create a random, temporary development pairing token. Only this token goes in the Blender panel. The upstream model key belongs in the server process environment. Launch Blender separately from the terminal that holds the upstream key.

PowerShell example for a free transport check:

```powershell
$env:AGAMA_DEV_TOKEN = python -c "import secrets; print(secrets.token_hex(32))"
Set-Clipboard -Value $env:AGAMA_DEV_TOKEN
$env:AGAMA_PROVIDER = "demo"
python -m backend
```

Open **Edit → Preferences → System → Network → Allow Online Access**. In the 3D Viewport open **N → Agama AI**, choose **Server demo**, enable **Development pairing**, paste the pairing token, enter a prompt and press **Send and Generate**. The server fixture makes one inset cube. The **Offline demo** remains available with online access disabled.

## Plan with a real model

Stop the demo server with Ctrl+C. Keep the pairing token in the same terminal. Select an available text model that supports non-streaming Chat Completions and JSON object output. Enter your own provider rates per million tokens to enable USD estimates. Omitting either rate displays an unavailable estimate.

**OpenAI, PowerShell**

```powershell
$env:AGAMA_PROVIDER = "openai"
$env:AGAMA_MODEL = Read-Host "OpenAI model ID enabled for your project"
$env:OPENAI_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host "OpenAI API key" -AsSecureString)).Password
python -m backend
```

**OpenAI-compatible endpoint, PowerShell**

```powershell
$env:AGAMA_PROVIDER = "compatible"
$env:AGAMA_BASE_URL = Read-Host "Provider HTTPS base URL including its API prefix"
$env:AGAMA_MODEL = Read-Host "Provider model ID"
$env:AGAMA_PROVIDER_KEY = [System.Net.NetworkCredential]::new('', (Read-Host "Provider API key" -AsSecureString)).Password
python -m backend
```

For Bash, set the same environment variables with `export`. For example:

```bash
export AGAMA_DEV_TOKEN="$(python -c 'import secrets; print(secrets.token_hex(32))')"
export AGAMA_PROVIDER=openai
read -rp 'Model ID: ' AGAMA_MODEL
read -rsp 'OpenAI API key: ' OPENAI_API_KEY
export AGAMA_MODEL OPENAI_API_KEY
printf '\nDevelopment pairing token: %s\n' "$AGAMA_DEV_TOKEN"
python -m backend
```

Select **Server AI** in the Blender panel. Enter the pairing token and describe a simple prop in your own words. For example, ask for a square side table, a planter with a raised rim or a desk lamp. Press **Send and Generate**. The panel remains usable while the server plans. **Cancel** discards the pending result. A successful response creates an editable collection and one undo step. Provider mode mismatches and invalid plans are surfaced as errors.

| Server variable | Meaning |
| --- | --- |
| `AGAMA_DEV_TOKEN` | Required local pairing secret, 32–128 ASCII letters/digits. Generate a fresh random value per session. |
| `AGAMA_PROVIDER` | `demo` by default, `openai` or `compatible`. Live mode requires an explicit selection. |
| `AGAMA_MODEL` | Exact API model identifier for real inference. |
| `OPENAI_API_KEY` | Used only by the OpenAI adapter, at `https://api.openai.com/v1/chat/completions`. |
| `AGAMA_BASE_URL`, `AGAMA_PROVIDER_KEY` | Compatible provider base and credential. The adapter appends `/chat/completions`. An explicit local inference service on a numeric loopback address can use HTTP without a key. |
| `AGAMA_INPUT_USD_PER_M`, `AGAMA_OUTPUT_USD_PER_M` | Optional decimal USD rates for one million input and output tokens. Set both before starting the server. |

The OpenAI adapter sends `max_completion_tokens`. Compatible endpoints must accept `max_tokens`, system/user messages and `response_format={"type":"json_object"}`. Both paths cap output at 4096 tokens. No model downloads are performed. [OpenAI Chat Completions reference](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)

## Test real generation

From the configured server terminal, run the following command with a Blender executable on PATH. It starts a disposable development server on an available loopback port and uses an isolated Blender profile. The live option submits three potentially billable prompts. It verifies nonempty editable meshes and distinct geometry signatures for the table, planter and lamp. Visual fidelity requires human inspection.

```sh
python scripts/check_blender.py --blender blender --planner live
```

For a free integration test, use `--planner demo`. Add `--ui` to that command to exercise the asynchronous UI and Undo in a temporary window. Unit tests use local HTTP test doubles for provider response shapes, errors and usage. Live inference was not verified during Phase 02 because provider credentials were unavailable.

## Iterative tasks

For iterative planning, select **Autonomous AI** with a live provider or **Dimensional brief** with the demo provider. Set both `AGAMA_INPUT_USD_PER_M` and `AGAMA_OUTPUT_USD_PER_M` before starting a live agent server. They are required for per-task admission. The following v1 limits and optional pricing apply to one-shot jobs. [Agent API v2, budgets and acceptance commands](../docs/autonomous-modeling.md)

For visual tasks, configure a Chat Completions model that accepts low-detail image inputs and JSON output. Both rate variables apply to planning and critique. [Visual review and live acceptance](../docs/visual-review.md)

Iterative clients can negotiate checkpoint assessment with `quality: true` on `POST /v2/tasks`. Supply full health and contact observations in feedback. The snapshot then includes repair count, follow-up cost, the request verdict and its evidence. A live finish invokes a separate metered semantic review. Limits are shared across the task. Pair extension 0.5 with the server from the same revision. [Self-correction protocol and limits](../docs/self-correction.md)

## API v1

The launcher binds to `127.0.0.1:8765`. Override the port with `python -m backend --port 8766` and set the same local port in Blender. Every endpoint requires `Authorization: Bearer <pairing token>`. The server checks the direct loopback peer and Host, rejects browser Origin and forwarding headers, disables proxy-header trust and has no CORS or public API docs. Run a single process. Pairing credentials identify separate local owners.

| Method and path | Behavior |
| --- | --- |
| `POST /v1/jobs` | Submit JSON with `job_id` (32 lowercase hex characters), `mode` (`live` or `demo`), `prompt` (1–512 characters) and `inspection` (empty or one numeric mesh summary). Returns 202 with a job snapshot. Same ID and input reuse the result, changed input returns 409. |
| `GET /v1/jobs/{id}` | Read state, provider, model, usage and the validated UTF-8 plan as a JSON string on completion. States are `planning`, `completed`, `failed` and `cancelled`. |
| `DELETE /v1/jobs/{id}` | Cancel a pending provider task and discard its result. Terminal jobs return their current state. |

```json
{"job_id":"aabbccddeeff00112233445566778899","mode":"live","prompt":"A small blue planter","inspection":[]}
```

Optional inspection sends the active mesh's base vertex, edge, polygon and triangle counts plus its Blender dimensions. Object names, vertex coordinates, renders, files and other objects are excluded. The summary is read-only planning context. All generated commands can refer only to new resources in the current job.

## Limits and failure handling

- Per process, allow 6 new jobs and 300 HTTP requests per rolling minute, with 2 jobs planning concurrently. Requests exceeding limits return HTTP 429. Input bodies are capped at 8 KiB. The v1 plan limit is 64 KiB.
- Each provider job has a 45-second deadline. Retry at most once on connect errors or HTTP 429. A read timeout or rejected plan ends the job. The Blender client makes at most two transport retries using the same job ID.
- Job snapshots include provider-reported input/output tokens, server elapsed milliseconds and an estimate from the configured rates. Missing counters or prices remain unknown. Server demo usage is zero. Displayed costs exclude provider-specific discounts or surcharges. A provider may bill work already submitted when a request times out or is cancelled.
- Job state lives in process memory. Lookup/submission prunes terminal jobs after five minutes. Restart discards transient tasks. Consented experience and its usage record persist in PostgreSQL. Job lookups and the private library are owner-scoped. The account-enabled host maintains a separate transactional ledger for paid modeling. [Billing setup](../docs/billing.md) Keep it on loopback.
- A 401 from the local service means the pairing token is wrong. A provider credential error refers to the server's environment. A 409 mode mismatch means the Blender planner choice and server provider disagree. An invalid model plan leaves the scene untouched.
