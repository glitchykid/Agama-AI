# Agama AI — Repository Instructions

## 1. Product mission
Agama AI is a commercial subscription-based autonomous 3D artist for Blender. It plans modeling tasks, uses Blender tools, inspects geometry and renders, corrects errors, and eventually improves through validated experience. It is not primarily a wrapper around text-to-mesh generators. The product consists of a Blender extension, an independent hosted AI service, and a public sales website with a customer account and subscription management.

Prioritize editable static props first. Game Ready workflows include asset-specific topology, triangle budgets, UVs, PBR maps, scale, export and later LODs; Render Ready workflows include shape, detail, materials, lighting and composition. Neither label may be claimed without relevant checks. Organic anatomy, people, dragons, rigging and professional-quality universal modeling are research goals, not guaranteed capabilities. Support creative control, non-destructive workflows and user ownership of existing scenes.

## 2. Engineering principles
- Read relevant instructions, existing code and Git status before changes. Preserve unrelated work. For multi-step tasks, make a short plan and then implement the requested scope.
- Prefer KISS, YAGNI, clear boundaries and practical modularity. Favor working vertical slices over empty modules, elaborate abstractions or premature microservices. Use DRY where behavior is genuinely shared; do not generalize speculative requirements.
- Keep code, identifiers, comments, commit messages, user-facing default text, documentation and AGENTS.md in English. README.md may include a Russian translation or link to README.ru.md. Communicate with the project owner in Russian unless requested otherwise. Design UI strings for future localization.
- Pin compatible dependencies, avoid unnecessary packages and use reproducible setup/build commands. Record significant architecture decisions and their trade-offs. Never present mocks, placeholders or untested behavior as production features.

## 3. Product architecture and compatibility
Use a monorepo with these intended boundaries; create directories only when they contain useful implementation or documentation:
- `addon/`: installable Blender extension (Python, Blender APIs, UI, local tool execution, scene inspection, previews and an API client).
- `backend/`: independent hosted service (agent orchestration, model provider adapters, job lifecycle, accounts, entitlements, usage metering and eventually experience learning). Python and FastAPI are initial candidates.
- `web/`: sales site, documentation, customer dashboard and subscription UI. TypeScript and Next.js are initial candidates; justify final choices before introducing them.
- `contracts/`: versioned transport/tool schemas and examples shared by contract, not by requiring Blender code on the server.
- `docs/`, `tests/`, `scripts/`: only as needed.

Blender 4.5 LTS is an initial compatibility baseline, not a promise of universal support. Verify official APIs, extension packaging and actual tested Blender versions. Target Windows, macOS and Linux over time; document verified platforms and limitations. No developer-specific CPU, GPU, RAM, absolute paths or vendor-specific inference runtime may be mandatory for customers. Blender's local modeling and rendering still depend on the scene and machine; benchmark and publish realistic requirements when measured. Use the Python version bundled with supported Blender releases. Keep heavy ML dependencies out of the extension; hosted inference is the default commercial path, optional local inference may be considered later. Do not silently download models or install system packages.

The hosted service must be independent of Blender source code and APIs, exchange versioned data over HTTPS, and never require importing `bpy`. The extension owns scene operations and the service owns hosted planning, model calls and account/usage policy. Start with a modular backend, not a fleet of services. Prefer standard, replaceable provider and payment interfaces only when needed. Use PostgreSQL for production account/billing data when introduced; choose other infrastructure based on measured needs. Do not select paid vendors, production regions, prices or public launch dates without owner approval.

## 4. Modeling and AI execution
- Use reviewed, allowlisted typed tools with explicit schemas, units, stable object identities, limits and actionable errors. Validate untrusted model output before executing. Reject unknown actions, non-finite numbers, oversized payloads and unauthorized object references.
- Use reusable geometry primitives, mesh edits, curves, modifiers and materials rather than a fixed asset catalog disguised as intelligence. A deterministic fixture is acceptable for testing only; label it clearly.
- Agent loop: interpret request → plan → execute bounded tool steps → inspect geometry/render → evaluate against criteria → optionally repair → report. Bound steps, retries, elapsed time, cost and memory. Support cancellation and avoid duplicate scene mutations on retries.
- Keep Blender responsive. Perform HTTP/inference outside Blender's main UI thread and dispatch all `bpy`/`bmesh` changes on the main thread. Avoid context-sensitive operators when stable data APIs are available. Clean up tasks and handlers on unregister.
- Scope operations to job-owned objects/collections by default. Preserve existing objects, selection and mode where practical. Require explicit permission before destructive edits, saving over files or exporting to new locations. Roll back failed operations or provide reliable undo. Never delete unrelated scene data.
- Treat prompts, references, retrieved documents, backend responses and generated scripts as untrusted. Never execute arbitrary generated Python, shell commands, eval/exec or remote scripts in Blender. Never expose unrestricted filesystem or network tools to the modeling agent.
- Distinguish technical checks from visual or anatomical quality. Use deterministic validators (finite coordinates, non-empty mesh, triangle counts, bounds, normals, topology and UV checks appropriate to asset type), multiview previews and later a vision critic. Preserve prior acceptable versions during repair.

## 5. Experience and learning
Store only authorized, useful experience with provenance: task specs, tool versions/parameters, metrics, errors, repairs, feedback and approvals. Start with retrieval and reusable reviewed strategies; do not call this neural weight training. Compare new strategies against baselines and held-out examples. User prompts, meshes, references and renders are not training data by default; separate opt-in is required for product improvement/training. Provide retention, export/deletion and opt-out controls as appropriate. Never leak experience or assets between tenants. Do not promote self-generated results solely because the agent approves them.

If skill synthesis is introduced, stage candidates outside the active tool registry, review and test in a disposable isolated environment with restricted network/filesystem access, then explicitly approve versioned promotion and rollback. A subprocess alone is not a security sandbox. The production agent must not rewrite its own deployed code, change billing/security policy or deploy itself. Fine-tuning requires a measured need, licensed/consented data, held-out evaluation and an explicit budget.

## 6. Commercial service, website and subscription
- The website must eventually contain a truthful landing page, actual examples, feature descriptions, pricing, FAQ, download/install instructions, account dashboard, subscription status, cancellation/manage billing and support/contact paths. No fake testimonials, metrics, pricing or capability claims.
- Design for a monthly subscription with transparent included usage, explicit limits and optional additional usage only with informed approval. Final plans, quotas, currencies, trials, payment provider, taxes, refunds and launch markets are product decisions, not assumed facts.
- Entitlements and usage limits are enforced server-side for hosted AI calls, not trusted from the addon or browser. Use per-user/tenant authorization, rate limits, job budgets and idempotent usage accounting. Never embed privileged API keys or payment secrets in the extension.
- When billing is implemented, use a hosted checkout/customer portal and verified, idempotent webhook processing. Handle renewal, cancellation, payment failure and reconciliation; verify ownership for all resources. Test in sandbox; do not charge real money or enable live payment credentials without approval.
- Use secure sign-in (e.g. browser/device authorization for addon), short-lived access credentials and appropriate secure storage, revocation and logout. Avoid unnecessary collection of personal information. Clearly disclose what scene data leaves Blender and ask permission before transmitting references, renders or files. Respect Blender online-access preferences. Redact secrets and customer content in logs. Provide timeouts, limits, retries, meaningful service errors and observability without exposing private data.
- Service interruptions or subscription cancellation must not delete, lock or corrupt existing user-created Blender assets. Keep ordinary local scene editing available. Test access control, tenant isolation and abuse paths before public beta.
- Never deploy to production, publish a release, register a domain, provision paid resources, switch billing live, change legal terms or expose customer data without explicit owner approval.

## 7. Licensing and distribution
Follow the Blender Foundation's guidance: distributed extensions using Blender Python APIs must use a GPL-compatible license and provide corresponding source to recipients with their GPL rights intact. Use GPL-3.0-or-later as the proposed extension license, subject to owner/legal review before distribution. Do not impose contractual or technical restrictions on recipients' GPL rights. The commercial value is hosted AI services, support and related offerings, not preventing users from redistributing GPL code.

Keep the independent backend and website outside the Blender API/code boundary; determine their commercial licensing separately. Do not place a blanket GPL or proprietary license over the whole monorepo without approval. Record license boundaries, third-party notices and source distribution obligations. Audit dependencies, datasets, asset licenses and model/provider commercial terms before use. Do not assume official Blender Extensions marketplace eligibility for a paid-service product; plan independent distribution through the product website and review applicable rules before publication. Do not claim legal compliance is complete until reviewed.

References: https://www.blender.org/support/faq/ ; https://www.blender.org/about/license/ ; https://extensions.blender.org/terms-of-service/ .

## 8. Git and GitHub workflow (required)
Canonical repository: `https://github.com/glitchykid/Agama-AI.git` (`origin`). Default branch: `main` (verify at start). The owner authorizes routine commits and pushes of task-scoped, reviewed changes to this repository.

- Inspect `git status`, current branch, remotes and remote history. Initialize or clone only as appropriate; never overwrite existing work, reinitialize a populated repository or replace a conflicting origin silently. Fetch before integrating changes; preserve unrelated user changes. Use an existing task branch when assigned; otherwise use `main` for the first bootstrap of an empty repository and a task branch for subsequent changes unless the owner directs otherwise. Follow branch protection; never bypass it.
- Commit each coherent completed task after reviewing the diff and running relevant checks. Stage only intended files; use clear English Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`). Update docs with behavior changes. Never commit secrets, credentials, private customer data, model weights, caches, virtual environments, node_modules, generated builds or unrelated files.
- Push the task branch to `origin` after the commit, setting upstream when needed (`git push -u origin <branch>`). For protected branches use a pull request; do not merge without authorization. Never force-push, reset shared history, disable protections, publish releases or push to other remotes without approval. On non-fast-forward or conflicts, inspect and resolve safely or report the blocker.
- If authentication, network access, permissions, Git identity or protection blocks a commit/push, report the exact failure and preserve local changes. Never invent credentials, change global Git config without approval, or claim a push succeeded when it did not.
- End each implementation task with branch, commit SHA, push result, remote link if available, test results and limitations. No empty commits for no-op tasks.

## 9. Testing, CI and definition of done
- Pure Python unit tests for tool parsing, validation, limits, provider contracts and failures; no live paid AI dependency for unit tests. Use a clearly named deterministic demo/test provider.
- Blender background integration smoke tests against a configured Blender executable: registration/unregistration, real geometry, materials, scene inspection, rejection of malformed commands, isolation and failure cleanup. Assert actual geometry and metrics, not only lack of exceptions. Document manual UI checks when UI changes.
- When backend/web exist, add tests for API contracts, authorization, tenant isolation, billing/webhook idempotency, job cancellation/limits, and critical browser flows. CI should run relevant lint, type checks, tests and packaging; do not label an unexecuted job as passed. Use test secrets and mocks, never production credentials.
- Maintain English README.md with exact setup/build/test/install commands, implemented features, known limitations and supported environment. Keep roadmap and architecture notes consistent with reality. Russian documentation is optional and must not contradict English.
- A task is complete when requested behavior is implemented, applicable tests run where possible, docs updated, diff reviewed, and changes committed/pushed as above. If Blender or other required dependencies are unavailable, explicitly report unverified runtime behavior. Do not advance to the next milestone without a request.

## 10. Phase 01 contributor entry points

- The canonical remote uses Git's SHA-256 object format. Clone it for new workspaces and keep CI checkout compatible with SHA-256 repositories.
- Keep the v1 wire reference and example aligned with the standalone validator in `contracts/v1/contract.py`. Copy that module verbatim to `addon/agama_ai/contract.py` for direct Blender ZIP builds. CI checks copy parity. The backend imports only the standalone contract. Blender implementations live in `modeling.py`.
- Run the unit suite and the installed-ZIP smoke check documented in README.md after tool or packaging changes. Use `scripts/check_blender.py --ui` with the documented Python interpreter and Blender executable for panel and Undo/Redo changes.
- For backend integration changes use `--planner demo` in the installed-ZIP suite. Only use `--planner live` when a real configured provider and permission for the associated usage are available. Distinguish transport fixtures from measured live generation.
- Keep both v2 modules (`agent_contract.py` and `quality.py`) identical in `contracts/v2/` and the installed extension. Run `--agent brief` for iterative modeling changes. This also runs the damaged-asset suite and checks candidate rollback on real Blender geometry.
- Run `--game` for game preparation changes. Check the installed extension, packed images, both profile outputs and the relocated-file reimport results before reporting technical acceptance.
- Run `--render` for Render Ready changes and `--render --eevee` on a graphics-capable machine. Verify the retained preview measurements, saved scene, image sequence and cancellation through the installed extension.
- For experience changes run `scripts/check_memory.py` against disposable PostgreSQL and Blender as documented. Preserve per-task consent, paired-owner isolation, the review gate and held-out comparison.
- For skill changes run the Linux `scripts/check_memory.py --skills` suite documented in docs/skill-evolution.md. Only isolated Blender evidence and explicit operator review may activate a private revision.
- For website changes run the build, type, formatting and browser checks in web/README.md. Link product claims to verified evidence and keep private legal working files outside Git, public routes and the web export.


## Account integration checks

- Keep the account host on the numeric loopback origin. The modeling API in account mode must derive the owner from a live, scoped device credential. Keep development pairing as a separate server mode.
- Run the account acceptance suite in a disposable PostgreSQL cluster after changing login, device grants, usage history or deletion. The account guide describes the installed Blender check and optional browser UI path. Keep credentials out of Blender files, subprocess arguments, test logs and generated artifacts.

- Run the disposable PostgreSQL suite with `--billing` for subscription, inference metering or webhook changes. Use `--accounts --billing` with Blender for the installed client and browser paths. Keep public prices separate from sandbox fixtures. Never use live payment credentials in these checks.


## Release candidates

Use the exact reviewed source inventory and checksum for distributable RC bytes. Rehearse update and downgrade with the last beta in the local Git history. The release receipt describes an internal build; CI does not publish it. Changes to the candidate process should follow the build and restore checks in [release operations](docs/release-operations.md).

## Organic modeling checks

Run the installed extension suite with --organic for changes to organic guides, sculpts, projection or rigging. Keep the v2 loft validator identical on the server and extension. Preserve the independent stage baselines, per-source provenance and the distinction between measured technical improvements and expert artistic assessment.
