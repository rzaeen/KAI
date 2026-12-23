# KAI Design Decisions (v0.1.0)

| # | Decision | Rationale | Alternative rejected |
|---|---|---|---|
| 1 | Python 3.12 + FastAPI + Pydantic v2 for the engine | Stable on Windows and Linux, async-first, strong typing | Node backend (weaker local AI ecosystem) |
| 2 | Namespace packages by responsibility (`kai_core`, `kai_models`, `kai_memory`, `kai_tools`, `kai_skills`, `kai_agents`, `kai_scheduler`, `kai_gateway`, `kai_api`) | Each component has its own `pyproject.toml`, tests and a narrow public API | One large package (harder to test/replace) |
| 3 | Dependency inversion: `kai_core` defines Protocols (`ModelProvider`, `Tool`, `MemoryStore`, `ApprovalCallback`); implementations are injected | Core can be unit-tested with fakes, no network needed | Core importing concrete providers |
| 4 | SQLite + FTS5 via stdlib `sqlite3` | Zero native build deps, portable, works offline | SQLAlchemy (extra layer for little gain), vector DB (not needed yet) |
| 5 | Provider layer with plain `httpx` for Ollama, OpenAI-compatible and Anthropic | One dependency, full control over streaming and errors, no SDK version churn | Official SDKs (heavier, multiple dependencies) |
| 6 | Permissions in one `PermissionEngine` with levels `read < write < execute < dangerous` | Central audit, easy to test; every sensitive tool call requires an explicit approval callback | Scattering checks inside tools |
| 7 | Workspace jail: file operations resolve paths and reject anything outside configured allowed roots | Prevents accidental damage outside the project | No restriction |
| 8 | Terminal / Python tools run with timeout, cwd in workspace, scrubbed env, and deny-list of destructive patterns | Safe defaults; full shell remains approval-gated | Free shell |
| 9 | Agent loop budgets: `max_steps`, `max_seconds`, `max_tool_calls`, `max_tokens` | No infinite loops; predictable cost | Unbounded ReAct |
| 10 | Chat transport: WebSocket for live events + REST for resources | Bidirectional approval flow and streaming | Polling |
| 11 | Frontend: React + TypeScript + Vite + Tailwind, hand-written CSS variables design system | Fast build, small bundle, full RTL via logical properties | Heavy component framework |
| 12 | Desktop shell: Tauri 2 (`apps/desktop/src-tauri`) loading the built web app | Small binary, uses system WebView2/WebKit if available | Electron (large footprint) |
| 13 | i18n: typed dictionary `ar`/`en` with `dir` switching at runtime, no reload | Arabic-first requirement | Separate builds per locale |
| 14 | API keys stored in the user data dir (`%APPDATA%/KAI` or `~/.kai`), chmod where supported, masked in all API responses and logs | Secrets never in repo or chat | `.env` in project |
| 15 | Skills: `SKILL.md` with YAML frontmatter; a skill can only narrow tool permissions, never widen | Safe extensibility | Letting skills register arbitrary permissions |
| 16 | Scheduler: tiny asyncio tick loop + SQLite jobs, cron via `croniter` | Pause/resume/history with minimal code | Full cron library / OS scheduler |
| 17 | Brand: user-supplied `IMG_2720.png` copied to `assets/brand/`, geometric KAI mark as SVG | Official identity reference | Generated placeholder characters |
| 18 | Testing: fakes for model providers, a real local mock OpenAI-compatible server for streaming/tool-calling tests, and live Ollama test gated by env | Deterministic CI without network | Skipping integration tests |
