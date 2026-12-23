# License & Dependency Audit

## Hermes Agent

- **Repository:** https://github.com/NousResearch/hermes-agent (commit `89c52017`, 2026-12-23)
- **License:** MIT — `Copyright (c) 2025 Nous Research`. Verified by reading `LICENSE` and `pyproject.toml` (`license = "MIT"`).
- **Usage in KAI:** research only. No Hermes source files, assets, logo, UI, prompts or documentation were copied into KAI. KAI re-implements ideas with an original structure. The `research/hermes-agent/` clone is kept for study and is excluded from the KAI distribution and release archives.
- **Assets:** Hermes banner/logo under `assets/` and app-store badges were **not** used. KAI brand assets were derived only from the user-supplied character image `IMG_2720.png` (official KAI identity reference).
- **Credentials:** none read or reused from the local Hermes installation or from the cloned repository.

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

KAI is an independent **Apache-2.0** project. No third-party code was copied into it; the only external identity asset is the user-supplied KAI character image, placed under `assets/brand/`.
