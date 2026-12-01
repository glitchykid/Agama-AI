# Agama AI

**Your Autonomous 3D Artist.**

[English](#overview) | [Русский](#русский)

## Overview

Agama AI is a planned commercial Blender extension and subscription service for editable 3D asset creation. Its goal is to plan and execute modeling operations using Blender tools, inspect the resulting geometry and renders, refine the asset and learn from validated experience. Initial development focuses on static props for artists, game developers and independent studios.

## Development status

**Phase 01 · pre-alpha, version 0.1.0.** The offline demo builds an editable fantasy dagger with a blue faceted blade, scalloped guard, ridged grip and amethyst pommel. Each Generate action creates a new collection containing four mesh objects, four Principled materials and a live Bevel modifier on the guard. All nonblank prompts within the length limit produce this fixed example.

The extension runs entirely inside Blender. No account, API key, network connection or separate ML runtime is required. Hosted planning, visual critique, autonomous repair, training, a website and billing are future work. Technical counts alone do not establish Game Ready or Render Ready quality.

## Build and install

Use Blender 4.5 LTS and Python 3.11 or newer for the developer commands below. Blender itself supplies the extension runtime. Run commands from the repository root. Add the Blender executable to PATH or pass its path with `--blender`. The build and tests require only the Python standard library and Blender.

```sh
python scripts/check_blender.py --blender blender
```

This builds and validates the ZIP using Blender's extension CLI, installs it in a temporary profile, runs the background integration suite and writes the verified package to `dist/agama_ai-0.1.0.zip`.

To build only, create `dist` if needed and run Blender directly.

```sh
python -c "from pathlib import Path; Path('dist').mkdir(exist_ok=True)"
blender --command extension build --source-dir addon/agama_ai --output-dir dist
blender --command extension validate dist/agama_ai-0.1.0.zip
```

1. In Blender, open **Edit → Preferences → Get Extensions**.
2. Open the upper-right menu, choose **Install from Disk**, and select `dist/agama_ai-0.1.0.zip`.
3. Ensure **Agama AI** is enabled in **Preferences → Add-ons**. [Blender 4.5 installation guide](https://docs.blender.org/manual/en/4.5/editors/preferences/extensions.html)

## Try the demo

1. Open a scratch scene in Object Mode. The prop appears at the world origin. Hide the default cube in the Outliner if it obscures the result.
2. In the 3D Viewport press **N**, open **Agama AI**, leave the default prompt or enter up to 512 characters, then click **Generate**.
3. Find the new **Agama AI · …** collection in the Outliner. In front view, inspect the four parts. Use Material Preview or set Solid shading's Color Type to **Material** to see their colors.
4. The panel reports the collection name and measured triangles. Enter Edit Mode on a part to inspect its base geometry. Each intentional Generate makes a separate collection at the same origin.
5. Immediately after Generate, use **Edit → Undo** to remove that job and **Redo** to restore it. An empty prompt shows an error. Disabling the extension leaves the meshes editable.

## Development and testing

```sh
python -m unittest discover -s tests -p "test_*.py" -v
python scripts/check_blender.py --blender blender
python scripts/check_blender.py --blender blender --ui
```

The optional `--ui` run opens a temporary Blender window, displays the installed panel, performs Generate, Undo and Redo, and saves an actual viewport capture to `dist/demo-viewport.png`. Both integration modes isolate preferences and extension files from the user's normal profile. For a manual UI check, also try a blank prompt, switch to Edit Mode and disable/re-enable the extension.

For the optional contributor lint check, create a virtual environment and use the same pinned tool as CI.

```sh
python -m venv .venv
```

Activate it with `.venv\Scripts\Activate.ps1` in PowerShell or `. .venv/bin/activate` in a POSIX shell, then run

```sh
python -m pip install ruff==0.14.6
ruff check addon scripts tests
```

Local checks ran on Windows x64 with Blender 4.5.16 LTS and 5.3.0 in background mode. The windowed check ran on 4.5.16. The LTS fixture produced **4 meshes and 786 evaluated triangles**. Background tests check all 13 tool handlers, actual geometry and materials, extension registration, object ownership, replay and rollback. GitHub Actions is configured to run lint, unit tests and the installed-ZIP suite on Linux with a checksum-pinned Blender 4.5.16 archive. macOS and other Blender patch versions require verification.

## Repository layout

| Path | Contents |
| --- | --- |
| `addon/agama_ai/` | Installable extension source, manifest, tool contract, provider, inspector and component license |
| `contracts/v1/` | Wire format reference and executable example |
| `scripts/` | Reproducible build, installation and integration runner |
| `tests/` | Standard-library unit tests, Blender background checks and windowed Undo/Redo check |
| `.github/workflows/` | CI checks |
| `docs/architecture.md` | Execution boundaries, limits, design decisions and licensing |

The [architecture notes](docs/architecture.md) describe the path from provider to editable geometry. The [v1 contract](contracts/v1/README.md) lists the tools, parameter units, limits and result fields. Read [AGENTS.md](AGENTS.md) before changing the project. Future `backend/` and `web/` components will be added when their first vertical slices are implemented. See the [roadmap](ROADMAP.md).

## Known limitations

- The demo ignores prompt semantics. Generation uses one synchronous local plan. There is no remote inference, multiview critic or repair loop.
- The first contract supports job-owned meshes, one live modifier per object and one assigned material per mesh. Face references follow the current base mesh's ordering.
- Integrity checks measure technical properties. UV layout, texture maps, self-intersections, global normal orientation, export validation and artistic quality need separate checks.
- Assets appear at a fixed origin. Scene-aware placement, hardware benchmarks and broad platform validation remain open.

## Licensing and commercial model

The extension manifest specifies GPL-3.0-or-later and the ZIP includes the extension source and license text. Public distribution is pending owner and licensing review. Future hosted capabilities are intended to be subscription-based. The independent service and website have separate licensing decisions ahead. Pricing and payment terms are open. [Blender licensing FAQ](https://www.blender.org/support/faq/)

## Русский

Agama AI — проект автономного 3D-художника для Blender. В Phase 01 работает локальная демонстрация: кнопка Generate создаёт редактируемый декоративный кинжал и показывает результат проверки геометрии. Для установки соберите ZIP командой выше и выберите **Install from Disk**. Панель находится в **3D Viewport → N → Agama AI**. Облачный ИИ и подписки запланированы на будущие этапы.
