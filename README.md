# Agama AI

**Your Autonomous 3D Artist.**

[English](#overview) | [Русский](#русский)

## Overview

Agama AI is a planned commercial Blender extension and subscription service for editable 3D asset creation. Its goal is to plan and execute modeling operations using Blender tools, inspect the resulting geometry and renders, refine the asset and learn from validated experience. Initial development focuses on static props for artists, game developers and independent studios.

## Development status

**Phase 17 / real AI quality audit.** The integrated branch contains all sixteen earlier phases. Seventeen independent briefs, six-view Blender evidence collection, an offline HTML comparison and artist review are available. No catalog task has a verified live AI result yet. [Capability audit](docs/quality-audit.md) · [Run the benchmark](docs/modeling-benchmark.md) · [Quality priorities](docs/quality-roadmap.md)

**Phase 16 / offline fine-tuning research.** A private dataset builder, paired repair-policy benchmark, bounded LoRA worker and shadow registry are available. Four replayed technical repairs were already solved by existing tools. The approved training corpus currently contains zero examples. [Reproduce the decision and experiment](docs/neural-fine-tuning.md)

**Phase 15 / 1.1.0-rc.1 organic modeling study.** Build, pose and inspect editable organic models in Blender. Four independent tests measure form, proportions, facial relief and wing coverage. [Organic Modeling workflow, benchmarks and provenance](docs/organic-modeling.md)

**Phase 14 / 1.0.0-rc.1 · internal release candidate.** The reviewed extension can be installed, upgraded and rolled back in a supervised Blender environment. Public sales remain on hold. [Release changes](CHANGELOG.md) · [Audit and launch blockers](docs/release-audit.md) · [Operator runbook](docs/release-operations.md)

**Phase 13 · private beta preparation.** The invitation-only account host, consent controls, private feedback, backup drill and modeling benchmarks are available for supervised evaluation. Real participant results and public launch approval are pending. [Private beta setup and release gates](docs/private-beta.md)

**Phase 12 · subscriptions and billing sandbox.** An account can simulate monthly checkout, manage its plan and inspect a PostgreSQL credit ledger. The server reserves credits for model calls, meters provider usage, releases unused credits and reports estimated cost and contribution. [Try sandbox billing and reproduce the tests](docs/billing.md)

**Phase 11 · private accounts and Blender device access.** Register and verify an email, connect Blender through the browser and review your job history, usage, sessions and devices. The account service runs on loopback with PostgreSQL. [Set up and test accounts](docs/accounts.md)

**Commercial website.** The English Next.js site has nine public pages with verified Blender artwork. Pricing and public hosting are pending. Two legal review pages remain private to a developer checkout. [Run the website and its browser checks](web/README.md)

**Validated private skills.** The private skill registry mines typed tool sequences from separately authorized tasks. Developers can test, approve, optimize and roll back revisions. The agent can compose published skills in a new model. [Skill evolution and acceptance tests](docs/skill-evolution.md)

Experience Memory stores opt-in modeling evidence in PostgreSQL. The agent can consult the owner's reviewed strategies before planning a related task. On two held-out dimensional briefs, reuse reduced planning from four calls to three with zero outstanding geometric checks. [Setup, privacy controls and comparison](docs/experience-memory.md)

Render Ready can model a static prop through the existing planner, build an independently editable studio scene and render a still or turntable. A local image comparison evaluates one bounded correction to composition, finish and lighting. [Render Ready guide](docs/render-ready.md)

Game Ready turns a selected Agama prop into an editable high/low asset, baked PBR textures, LODs, convex collision and verified FBX, glTF or GLB exports. The validation report records triangle budgets, shape error, UVs, texel density, bake coverage and round-trip measurements. The agent can also enforce a triangle budget during modeling. Unity and Unreal profiles have Blender-side acceptance checks. Native editor verification remains open. [Game Ready workflow and examples](docs/game-ready.md) · [Self-correction](docs/self-correction.md)

## Build and install

Use Blender 4.5 LTS and Python 3.11 or newer for the developer commands below. Blender itself supplies the extension runtime. Run commands from the repository root. Add the Blender executable to PATH or pass its path with `--blender`. Building the extension requires only the Python standard library and Blender.

```sh
python scripts/check_blender.py --blender blender
```

This builds and validates the ZIP using Blender's extension CLI, installs it in a temporary profile, runs the offline background checks and writes the verified package to `dist/agama_ai-1.1.0-rc.1.zip`.

The verified installer is accompanied by a SHA-256 checksum. From a clean committed checkout, generate its local source receipt:

```sh
python scripts/release_receipt.py
```

1. In Blender, open **Edit → Preferences → Get Extensions**.
2. Open the upper-right menu, choose **Install from Disk**, and select `dist/agama_ai-1.1.0-rc.1.zip`.
3. Ensure **Agama AI** is enabled in **Preferences → Add-ons**. [Blender 4.5 installation guide](https://docs.blender.org/manual/en/4.5/editors/preferences/extensions.html)

## Choose a planner

| Blender panel mode | Result |
| --- | --- |
| **Organic Modeling** | Edit a local anatomical guide, build a sculpt with a projected cage and skeleton, then check the posed surface. |
| **Render Ready** | Present a selected Agama prop or create one from a brief. Choose a look, finish, camera aperture, engine and destination. The package contains the image, editable scene and visual review. |
| **Game Ready** | Select an Agama part, choose an output directory and export settings, then **Prepare and export**. The offline worker validates the package before publishing it to a new folder. |
| **Autonomous AI** | Decomposes a free-text request through the configured language model and plans the next tool batch from Blender's measurements. Both token rates are required. |
| **Dimensional brief** | Exercises the same task loop locally with a deterministic solver for text part lists and resize requests. Use the demo server. |
| **Server AI** | Plans from the user's text through the configured real model. Select the local port and connect your account (or enable **Development pairing** for the legacy server), then **Send and Generate**. Enable Blender online access. |
| **Server demo** | Exercises the same HTTP/job/Undo path with a fixed inset cube and zero model tokens. |
| **Offline demo** | Builds the original four-part decorative dagger locally. |

The [development server guide](backend/README.md) includes setup, pairing, supported provider fields, rates and error handling. In one-shot server modes, **Include active mesh metrics** shares counts and dimensions for one object. The two iterative modes share measurements of the task asset on each step. **Edit active Agama asset** scopes a new task to the selected part's collection.

## Try the offline demo

1. Open a scratch scene in Object Mode. The prop appears at the world origin. Hide the default cube in the Outliner if it obscures the result.
2. In the 3D Viewport press **N**, open **Agama AI**, leave the default prompt or enter up to 512 characters, then click **Generate**.
3. Find the new **Agama AI · …** collection in the Outliner. In front view, inspect the four parts. Use Material Preview or set Solid shading's Color Type to **Material** to see their colors.
4. The panel reports the collection name and measured triangles. Enter Edit Mode on a part to inspect its base geometry. Each intentional Generate makes a separate collection at the same origin.
5. Immediately after Generate, use **Edit → Undo** to remove that job and **Redo** to restore it. An empty prompt shows an error. Disabling the extension leaves the meshes editable.

## Development and testing

In an activated Python virtual environment:

```sh
python -m pip install -r backend/requirements.txt
python -m unittest discover -s tests -p "test_*.py" -v
python scripts/check_blender.py --blender blender --planner demo --agent brief --game --render
python scripts/check_blender.py --blender blender --planner demo --ui
```

The optional `--ui` run opens a temporary Blender window, displays the installed panel, performs Generate, Undo and Redo, and saves an actual viewport capture to `dist/demo-viewport.png`. Both integration modes isolate preferences and extension files from the user's normal profile. For a manual UI check, also try a blank prompt, switch to Edit Mode and disable/re-enable the extension.

For the optional contributor lint check, create a virtual environment and use the same pinned tool as CI.

```sh
python -m venv .venv
```

Activate it with `.venv\Scripts\Activate.ps1` in PowerShell or `. .venv/bin/activate` in a POSIX shell, then run

```sh
python -m pip install ruff==0.14.6
ruff check addon backend contracts scripts tests
```

Phase 03 background and windowed tests ran on Windows x64 with Blender 4.5.16 LTS. The installed extension produced a three-part shelf, a three-part instrument stand and a four-part folio perch. Each went through blockout, measured repair and detail. The windowed check exercises per-step Undo/Redo. CI runs lint, unit tests and the installed-ZIP suite on Linux with checksum-pinned Blender 4.5.16. For the current per-platform coverage and remaining manual checks, see the [RC audit](docs/release-audit.md).

## Repository layout

| Path | Contents |
| --- | --- |
| `addon/agama_ai/` | Installable extension source, manifest, tool contract, provider, inspector and component license |
| `web/` | English Next.js product site, source download instructions, real showcase and browser checks |
| `backend/` | Loopback FastAPI service, asynchronous provider adapters, job lifecycle, server configuration and setup guide |
| `contracts/v1/` | Wire format reference and executable example |
| `contracts/v2/` | Agent decision and observation validation, planning reference and acceptance criteria |
| `research/tuning/` | Offline dataset, benchmark, LoRA worker and private shadow registry |
| `scripts/` | Reproducible build, installation and integration runner |
| `tests/` | Standard-library unit tests, Blender background checks and windowed Undo/Redo check |
| `.github/workflows/` | CI checks |
| `docs/architecture.md` | Execution boundaries, limits, design decisions and licensing |

The [architecture notes](docs/architecture.md) describe the path from provider to editable geometry. The [v1 contract](contracts/v1/README.md) lists the tools, parameter units, limits and result fields. Read [AGENTS.md](AGENTS.md) before changing the project. See the [roadmap](ROADMAP.md) for future website and hosted-service work.

## Known limitations

- The two original demo modes produce fixed assets. Dimensional brief mode requires explicit dimensions, primitive shapes and placements. Free-text decomposition and artistic quality require evaluation with a real model. The development backend supports browser-authorized devices and legacy development pairing and keeps active task state in memory. Opt-in experience persists in PostgreSQL.
- The first contract supports job-owned meshes, one live modifier per object and one assigned material per mesh. Face references follow the current base mesh's ordering.
- Game Ready checks UV layout, baked maps and exported static mesh files. Mesh self-intersections, global normal orientation, artistic suitability and in-engine rendering or physics require separate review.
- Demo assets appear at the origin. Live placement follows the validated model plan. Hardware benchmarks and broad platform validation remain open.

## Licensing and commercial model

The extension manifest specifies GPL-3.0-or-later and the ZIP includes the extension source and license text. Public distribution is pending owner and licensing review. Future hosted capabilities are intended to be subscription-based. The independent service and website have separate licensing decisions ahead. Pricing and payment terms are open. [Blender licensing FAQ](https://www.blender.org/support/faq/)

## Русский

В режиме **Game Ready** выберите часть ассета Agama, бюджет треугольников, профиль движка, формат и папку. Кнопка **Prepare and export** создаёт отдельный комплект с редактируемым `.blend`, текстурами и отчётом по каждому повторно импортированному файлу. [Инструкция](docs/game-ready.md)

В Phase 05 режим **Dimensional brief** исправляет дефекты по размерному описанию. Чтобы повторить проверку, сдвиньте одну из созданных деталей, включите **Edit active Agama asset** и повторно отправьте исходное описание. Кнопка **Copy quality report** копирует измерения до и после каждого шага и причину остановки. [Пример с парными подставками](docs/self-correction.md)

В Phase 04 для анализа силуэта и сравнения с PNG-референсом включите **Share diagnostic images for this task**. [Руководство](docs/visual-review.md)

В Phase 03 в панели **3D Viewport → N → Agama AI** появились режимы **Autonomous AI** и **Dimensional brief**. Первый принимает свободное описание и требует настроенной языковой модели на сервере. Во втором проверены построение, коррекция размеров и правка существующего предмета по размерному описанию. Ключ модели задаётся только на сервере. [Запуск и примеры](docs/autonomous-modeling.md)
