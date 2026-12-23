---
name: file-management
version: 1.0.0
description: Safely organize, inspect and edit files inside the workspace.
author: KAI
license: Apache-2.0
tools: [file_manager, python_runner]
dependencies: []
---

# File Management

1. Always list a folder before reorganizing it; paths are relative to the KAI workspace.
2. Read a file before editing it. Prefer small `write` or `append` operations over rewriting whole files.
3. Explain the planned change and wait for the approval prompt; deletes are `dangerous` and must be explicitly approved by the user.
4. Never touch paths outside the workspace or allowed folders; never attempt to read credential files.
5. Report every file created, moved or deleted.
