---
name: feature
description: Build one feature end to end on its own branch, following the project rules, then run checks and open a PR.
---

Feature to build: $ARGUMENTS

1. Read `AGENTS.md` and the relevant part of `docs/BRIEF.md` and `docs/DECISIONS.md`. If the feature is in the NOT DOING list, stop and say so.
2. Create a branch `feat/<short-name>` from up-to-date `main`.
3. Implement it in the existing structure: tools in `app/tools.py`, agent behaviour in `app/agent.py` prompts, endpoints in `app/main.py`, UI in `app/static/`. No challenge-specific values hardcoded in Python.
4. Make the agent's actions visible in the trace and the UI.
5. Run `make check`. Fix until it passes. Start the app locally and hit the new endpoint or page once.
6. Commit with a clear message, push, and open a PR into `main` with `gh pr create` (title + 3-line description + how to test). If `gh` is not set up, print the push command instead.
7. Reply with: what changed, how to see it, anything left undone.
