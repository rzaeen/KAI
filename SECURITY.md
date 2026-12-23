# Security Policy

KAI executes agent-proposed actions on your machine. Security is a core design requirement, and we welcome responsible disclosure.

## Supported versions

| Version | Supported |
|---|---|
| 0.1.x | ✅ |
| < 0.1 | ❌ |

## Reporting a vulnerability

Please **do not open a public issue** for security problems. Report privately by opening a GitHub Security Advisory ("Report a vulnerability") on the repository, including:

- affected component and version,
- reproduction steps or proof of concept,
- impact assessment,
- any suggested fix.

You can expect an acknowledgement within 72 hours. We will coordinate disclosure and credit reporters unless you prefer to remain anonymous.

## Security model in 0.1.0

- **Permission engine** (`kai_core.permissions`): `read` runs automatically, `write` and `execute` require explicit approval unless auto-approved by the user, `dangerous` always requires approval and can never be auto-approved via settings. Headless paths fail closed.
- **Hard deny-list**: destructive shell patterns are rejected before any approval prompt.
- **Workspace jail**: file manager / terminal cwd / git repo / python runner are restricted to the workspace and optional `allowed_roots`.
- **Process hygiene**: child processes get a scrubbed environment (no keys/tokens), timeouts, and no interactive stdin.
- **Secret handling**: API keys live only in the user data directory (`providers.json`, owner-only permissions where supported); API responses mask them; memory redacts secrets in stored messages and refuses them in long-term memory/summaries.
- **Prompt injection**: tool, web, and file content is treated as untrusted data in the system prompt.
- **Gateway**: binds `127.0.0.1` by default, explicit CORS allow-list, optional bearer token (`KAI_TOKEN`) for all API/WS routes except `/api/health`.
- **Dependencies**: minimal runtime dependency set; no secrets or data committed to Git; CI runs tests in a clean environment.

## Known limitations to consider before exposing KAI

- Execution isolation is process-level (timeout, scrubbed env, workspace cwd), **not** an OS/container sandbox. Run KAI in a dedicated user account, VM or container if you give it untrusted tasks.
- The gateway has no multi-user accounts. Do not expose it to the public internet without your own authentication/reverse proxy and network controls.
- The browser tool runs a headless Chromium profile without a separate sandbox configuration; treat automated browsing of untrusted sites with the same care as a normal browser.
- Skills from third parties can influence agent behaviour through their instructions, though they cannot widen tool permissions beyond the active allow-list.

## Dependency auditing

```bash
pip install pip-audit && pip-audit
cd apps/web && npm audit
```

Run these before each release and record findings in the release checklist.
