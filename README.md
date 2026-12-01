# Agama AI

**Your Autonomous 3D Artist.**

[English](#overview) | [Русский](#русский)

## Overview

Agama AI is a planned commercial AI-powered Blender extension and subscription service for editable 3D asset creation. Its goal is to plan and execute modeling operations using Blender tools, inspect the resulting geometry and renders, refine the asset, and learn from validated experience.

The product is intended for 3D artists, game developers, designers and independent studios. Initial development focuses on static props; characters, anatomy and creatures are longer-term research goals.

## Development status

**Pre-alpha / planning.** This document describes the intended product, not an available release. No working addon, hosted AI service, customer website, subscription or production payment flow is claimed at this stage.

## Planned product components

- Blender extension: editable geometry, modeling tools, scene inspection and previews.
- Hosted AI service: planning, tool selection, validation, bounded repair and eventually validated experience learning.
- Website: product information, downloads, customer accounts and subscription management.
- Game Ready and Render Ready workflows, with asset-specific validation.

## Compatibility

The initial proposed baseline is Blender 4.5 LTS. Windows, Linux and macOS are intended targets; verified versions, platform support and hardware requirements will be published after testing. Hosted AI inference is intended to avoid requiring a dedicated high-end AI GPU on the customer machine. Local scene complexity and rendering still depend on the hardware.

## Getting started

Implementation has not yet been delivered. Installation, build and test commands will be documented as they become available. Contributors and coding agents should read [AGENTS.md](AGENTS.md) before making changes.

Repository: https://github.com/glitchykid/Agama-AI

## Licensing and commercial model

The planned distributed Blender extension will comply with Blender's GPL requirements, including corresponding source for recipients. The separate hosted AI service is intended to be subscription-based. Component-specific licenses and third-party notices must be finalized before distribution. See the [Blender licensing FAQ](https://www.blender.org/support/faq/). No pricing or subscription terms have been finalized.

---

## Русский

**Agama AI — автономный ИИ 3D-художник.**

Проект коммерческого аддона для Blender с облачным ИИ и подпиской. Система должна планировать моделирование, использовать инструменты Blender, проверять геометрию и рендеры, исправлять ошибки и накапливать проверенные навыки.

Первая цель — редактируемые статические предметы. Game Ready, Render Ready, персонажи, анатомия и фантастические существа будут развиваться поэтапно. Сайт будет предоставлять информацию о продукте, скачивание, личный кабинет и управление подпиской.

**Статус:** проектирование, pre-alpha. Рабочий аддон, сервер, сайт и платежи пока не реализованы. Предварительная целевая версия — Blender 4.5 LTS. Поддержка ОС и системные требования будут подтверждаться тестами; облачный ИИ не предполагает обязательную мощную видеокарту для инференса у клиента.

Перед разработкой прочитайте [AGENTS.md](AGENTS.md). Основная документация ведётся на английском. Лицензии отдельных компонентов и условия подписки будут определены до распространения продукта.
