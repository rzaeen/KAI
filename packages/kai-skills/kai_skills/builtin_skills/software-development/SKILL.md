---
name: software-development
version: 1.0.0
description: Plan, implement and verify code changes with small, tested steps.
author: KAI
license: Apache-2.0
tools: [file_manager, terminal, python_runner, git]
dependencies: []
---

# Software Development

Use this workflow when the user asks to build, fix or refactor code.

1. Understand first: read the relevant files with `file_manager` before changing anything.
2. State a short plan for non-trivial work, then implement in small edits.
3. After every change, run the project's tests or at least a syntax/import check via `python_runner` or `terminal` (these require user approval).
4. Read the failure output carefully and fix the cause, not the symptom. Never claim a test passed unless its output shows it passed.
5. Keep secrets out of code and logs. Do not add dependencies without a clear reason.
6. Summarize what changed, which files were touched, and what remains unverified.
