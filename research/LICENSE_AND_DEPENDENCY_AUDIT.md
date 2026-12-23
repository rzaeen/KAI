# License & Dependency Audit

## Hermes Agent

- **Repository:** https://github.com/NousResearch/hermes-agent (studied commits `89c52017` and `8b4caefc3c8939509164394f32bfa74999986ecd`, 2026-12-23)
- **License:** MIT — `Copyright (c) 2025 Nous Research`. Verified by reading `LICENSE` and `pyproject.toml` (`license = "MIT"`) at both baselines.
- **Usage in KAI:** research only. No Hermes source files, assets, logo, UI, prompts, skill texts, catalogs, revoked-skill data or documentation were copied into KAI. KAI re-implements ideas with an original structure (`research/HERMES_ANALYSIS.md`, `research/SKILLS_BOTS_DEEP_STUDY.md`). The `research/hermes-agent/` clone is kept for study and is excluded from Git and from the KAI distribution and release archives.
- **Assets:** Hermes banner/logo under `assets/` and app-store badges were **not** used. KAI brand assets were derived only from the user-supplied character image `IMG_2720.png` (official KAI identity reference).
- **Credentials:** none read or reused from the local Hermes installation or from the cloned repository.

## oh-my-hermes

- **Repository:** https://github.com/rlaope/oh-my-hermes (baseline commit `b73bc07bdb4e62f025471477a0cdcb38642089c1`, 2026-12-23)
- **License:** MIT — `Copyright (c) 2026 oh-my-hermes contributors`, verified by reading `LICENSE` with `git show`.
- **Brand assets:** the upstream README states that the Kami mascot and the oh-my-hermes / omher logos are trademark/brand assets **not covered by the MIT license**. They are not used or approximated in KAI.
- **Usage in KAI:** conceptual study only (`research/OH_MY_HERMES_STUDY.md`, `research/SKILLS_BOTS_DEEP_STUDY.md`). No source code, prompts, skill catalogs (`skills/`, `agent-skills/`), workflow/category names, toolkit files, bot templates, `omher-thread` protocol, documentation text, UI or assets were copied. The study clone `research/oh-my-hermes/` is git-ignored and excluded from release archives.
- **Note:** the local clone checkout is partial/sparse due to repository size; both studies read files directly from the git object store of the fetched HEAD (`README.md`, `docs/*`, `skills/`, `agent-skills/`, `src/`, `apps/omher/` tree). Only study documents were written.

## Hermes runtime dependencies (observed in `pyproject.toml`)

Hermes pins exact versions and splits provider SDKs into extras. Representative core dependencies read from the file:

| Dependency | Role | License (upstream, commonly) |
|---|---|---|
| pydantic | data validation | MIT |
| httpx | HTTP client | BSD-3-Clause |
| openai | OpenAI SDK | Apache-2.0 |
| anthropic | Anthropic SDK | MIT |
| requests | HTTP | Apache-2.0 |
| jinja2 | templates | BSD-3-Clause |
| prompt_toolkit | CLI TUI | BSD-3-Clause |
| croniter | cron parsing | MIT |
| rich | terminal rendering | MIT |
| ruamel.yaml | YAML | MIT |
| fire | CLI parsing | Apache-2.0 |
| firecrawl-anydoc | document extraction | not verified in this audit |

> These licenses were not individually fetched from PyPI metadata during this audit; they are listed only to show that Hermes' MIT license does **not** automatically cover them. KAI does not import or vendor Hermes or its dependencies. If any Hermes code is ever reused in the future, run `pip-licenses`/`reuse` and keep the MIT notice.

## KAI dependencies (v0.1.0)

All are consumed as normal installed packages (not vendored), so their licenses apply to the installed copies and are compatible with KAI's Apache-2.0 release.

| Package | License | Used by |
|---|---|---|
| fastapi, uvicorn, pydantic, httpx, PyYAML, croniter | MIT / BSD / Apache-2.0 (all permissive) | backend |
| pytest, pytest-asyncio | MIT / Apache-2.0 | tests |
| react, react-dom, vite, typescript, tailwindcss | MIT / Apache-2.0 | frontend build |
| vitest, @testing-library | MIT | frontend tests |
| tauri (Rust crates) | MIT / Apache-2.0 | desktop shell |

## Conclusion

KAI is an independent **Apache-2.0** project (the root `LICENSE` is the unmodified Apache License, Version 2.0; `NOTICE` carries the KAI copyright and the research-study acknowledgements). No third-party code, skill text, prompt or dataset was copied into it; the only external identity asset is the user-supplied KAI character image, placed under `assets/brand/`. The two upstream projects are MIT-licensed and were studied for ideas only; their brand assets (including the oh-my-hermes / omher logos and Kami mascot) are not used.
