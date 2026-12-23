---
name: system-diagnostics
version: 1.0.0
description: Inspect the local system and KAI health without changing anything.
author: KAI
license: Apache-2.0
tools: [system_info, file_manager, terminal]
dependencies: []
---

# System Diagnostics

1. Start with `system_info` to read OS, Python, CPU, memory and disk.
2. For KAI-specific issues, call the `kai doctor` command (terminal approval required) to check config, database and providers.
3. Run terminal diagnostics read-only: never delete files, edit the registry or change system settings.
4. Present findings as a short checklist: what is healthy, what is degraded, and the suggested next step.
5. Redact anything that looks like a token or personal path detail when reporting.
