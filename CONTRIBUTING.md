# Contributing to KAI

Thank you for helping build an Arabic-first, open autonomous agent framework! Contributions in Arabic or English are equally welcome.

## Ground rules

- Be respectful: read [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).
- Never commit API keys, tokens, passwords, personal data or `.env` files.
- Do not copy code or assets from other projects unless the license allows it and attribution is added (see `research/LICENSE_AND_DEPENDENCY_AUDIT.md`).
- Keep dependencies minimal and justified.
- Every feature needs tests. Do not claim a test passed unless you ran it.
- UI text must work in both Arabic (RTL) and English (LTR): add keys to both dictionaries in `apps/web/src/i18n.tsx`.

## Development setup

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -e packages/kai-core -e packages/kai-models -e packages/kai-memory \
            -e packages/kai-tools -e packages/kai-skills -e packages/kai-agents \
            -e packages/kai-scheduler -e packages/kai-gateway -e packages/kai-telegram -e packages/kai-channels -e packages/kai-bots -e packages/kai-api
pip install pytest pytest-asyncio ruff
cd apps/web && npm install && cd ../..
```

Run everything:

```bash
python -m pytest                      # unit + integration + security
cd apps/web && npm test && npm run build
python -m pytest tests/e2e -m e2e     # needs playwright + chromium
```

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for a deeper guide.

## How to add...

### A model provider

1. Create a class in `packages/kai-models/kai_models/` implementing `stream`, `list_models`, `test_connection` (see `OllamaProvider` / `OpenAICompatProvider`).
2. Map your `kind` in `kai_models/factory.py`.
3. Add the provider defaults in `kai_models/store.py` if it is built-in.
4. Add tests with `httpx.MockTransport` in `tests/unit/test_models.py`.
5. Add UI labels for your kind in `apps/web/src/panels/ModelsPanel.tsx` and `i18n.tsx`.

### A tool

1. Subclass `kai_core.tools.Tool` in `packages/kai-tools/kai_tools/builtin/`.
2. Define `name`, `description`, `parameters` (JSON Schema), `permission` (`read`/`write`/`execute`/`dangerous`), `timeout`, and `execute(args, ctx) -> ToolResult`.
3. Never bypass `PermissionEngine`; resolve file paths against `ctx.workspace` and `ctx.allowed_roots`.
4. Register it in `create_default_registry()` and add tests in `tests/unit/test_tools.py` and `tests/security/test_security.py`.

### A skill

Built-in skills live under `packages/kai-skills/kai_skills/builtin_skills/<category>/<name>/SKILL.md` (the five core skills stay at `<name>/SKILL.md`). Create the folder with its `SKILL.md`:

```markdown
---
name: my-skill
version: 1.0.0
category: writing
description: One line description
tags: [writing]
triggers: ["عبارة إطلاق"]
author: Your Name
license: Apache-2.0
tools: [file_manager]
dependencies: []
---

# Instructions
Clear, step-by-step guidance for the agent.
```

Optional support folders (`references/`, `templates/`, `assets/`, `scripts/`) stay inside the skill directory. A skill can only narrow tools, never grant permissions. Run `python -m pytest tests/unit/test_builtin_skills_library.py tests/unit/test_skill_loader_v2.py -q` after adding one.

Users can create skills from **Skills → Create skill** in the UI or `POST /api/skills`, and install/manage packages with `kai skills list|install|enable|disable|catalog` (see [docs/SKILLS.md](docs/SKILLS.md)).

### A language

Add a dictionary in `apps/web/src/i18n.tsx` implementing `Record<Key, string>` and register its direction. Arabic is the default.

## Pull requests

- Keep changes focused; describe what changed and why.
- Include the test commands you ran and their output summary.
- Update `PROJECT_STATUS.md` and `CHANGELOG.md` when you complete a feature.
- Use the pull request template.
