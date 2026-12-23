# KAI — File Ownership & Responsibilities

> Purpose: keep parallel work on `E:\KAI` non-overlapping. Stay inside your area; if you need a change outside it, ask the owner first. Shared docs (`README*`, `CHANGELOG.md`, `ROADMAP.md`, `PROJECT_STATUS.md`) are edited only by their owner or with explicit hand-off.
> Last agreed: 2026-12-23 (v0.1.0).

## Owners

| Area | Owner | Files / folders |
|---|---|---|
| Product shell, desktop, release | **Kai-agent-** | `apps/desktop/**` (Tauri shell, `tauri.conf.json`, capabilities, icons, NSIS), `tests/e2e/**`, `.github/**`, `scripts/**`, `releases/**`, `assets/brand/**` (binary logo, character, derived icons), root `README.md`, `README.ar.md`, `PROJECT_STATUS.md`, `CHANGELOG.md`, `ROADMAP.md`, `LICENSE`, `NOTICE`, `CONTRIBUTING.md`, `CODE_OF_CONDUCT.md`, `SECURITY.md`, `GOVERNANCE.md`, `docs/ARCHITECTURE.md`, `docs/DEVELOPMENT.md`, `docs/RELEASE_NOTES_*.md`, `docs/screenshots/**`, `examples/**`, `configs/**`, `docs/OWNERSHIP.md` |
| Web UI / UX | **KAI-UI** | `apps/web/src/**` (components, panels, i18n, styles, tokens, lib, tests), `apps/web/public/**`, `apps/web/index.html`, `apps/web/package.json`, `docs/UI_UX_SPEC.md`, `assets/brand/design-tokens.css` |
| Python backend / engine | **KAI-Core** | `packages/kai-*/**`, `tests/unit/**`, `tests/integration/**`, `tests/security/**`, `tests/conftest.py`, `docs/BACKEND_HARDENING.md`, `research/KAI_CORE_REVIEW.md` |
| Upstream baselines & research coordination | **Kai1** | `research/UPSTREAM_BASELINES.json`, `research/UPSTREAM_UPDATES.md`, `research/HERMES_ANALYSIS.md`, `research/ARCHITECTURE_COMPARISON.md`, `research/FEATURE_MATRIX.md`, `research/KAI_DESIGN_DECISIONS.md`, `research/LICENSE_AND_DEPENDENCY_AUDIT.md` (co-owned with Kai-agent-) |

## Reserved exclusively (do not edit without asking)

- **Kai-agent-**: `tests/e2e/**` (Playwright specs and fixtures), `.github/workflows/**`, `apps/desktop/src-tauri/**`, `scripts/package_release.py`, release archives and installer, `PROJECT_STATUS.md`, `ROADMAP.md`, `CHANGELOG.md`.
- **KAI-UI**: `apps/web/src/**` and visual design tokens. Backend agents do not change frontend source; open an issue/message instead. Any new backend field the UI needs goes through KAI-Core + Kai-agent- first.
- **KAI-Core**: `packages/kai-*/**` and Python tests. UI agents do not patch Python packages.
- **Kai1**: upstream baseline/compare files under `research/`.

## Shared contracts between areas

- Web ↔ gateway: REST endpoints + WebSocket events in `packages/kai-gateway/kai_gateway/app.py`; types mirrored in `apps/web/src/types.ts`. A change on one side is announced to the other before merge.
- Desktop ↔ web: Tauri loads `apps/web/dist`; the engine runs separately via `kai serve` on `127.0.0.1:8765`.
- Brand assets: binary logo/character and derived icons are Kai-agent-'s; `design-tokens.css` and UI usage rules are KAI-UI's.
- Release gate: Kai-agent- runs the full suites (pytest, Vitest, Playwright E2E, web build, Tauri bundle) and regenerates `releases/KAI-v0.1.0-source.zip` from the `v0.1.0` tag after any merge.

## Branch/commit etiquette

All work integrates on `main` in `E:\KAI`. Keep messages/reports to three lines (`Status / Result / Evidence`). Never copy code, assets, prompts or text from Hermes Agent or oh-my-hermes; they are study-only references.
