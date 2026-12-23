---
name: github-workflow
version: 1.0.0
description: Prepare clean commits and pull request descriptions with git.
author: KAI
license: Apache-2.0
tools: [git, terminal, file_manager]
dependencies: [git]
---

# GitHub Workflow

1. Check `git status` and `git diff` before staging anything.
2. Make sure no secrets, virtual environments, large archives or personal files are staged.
3. Stage specific paths, then commit with a clear message. Both `add` and `commit` require user approval.
4. Never push, force-push or change remote history without explicit user instruction.
5. For a pull request, summarize the change, how it was tested, and any open risks.
6. If `gh` is not installed or not logged in, prepare the local steps and tell the user the single command they need to run.
