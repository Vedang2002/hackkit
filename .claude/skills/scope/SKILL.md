---
name: scope
description: Propose 3 build directions scored against the judging criteria, then turn the chosen one into a task plan split by team role. Use after /ingest.
---

Read `AGENTS.md`, `docs/BRIEF.md`, `docs/DECISIONS.md`, `docs/INTERVIEWS.md`.

If no direction has been decided yet:
- Propose exactly 3 directions. For each: one-line pitch, the demo moment the jury sees, how it scores on each judging criterion (be harsh), what could kill it, and hours to a working demo.
- Recommend one and say why. Stop and wait for the team to choose.

If a direction is decided (in `docs/DECISIONS.md` or in: $ARGUMENTS):
- Write the plan into `docs/DECISIONS.md` (top): MVP scope, explicit NOT DOING list, and a task list grouped by the roles in `AGENTS.md`, each task under 2 hours, each with a done-check.
- Order tasks so a thin end-to-end version (data in → agent acts → UI shows it → deployed) works first, then deepen.
- Put the feature freeze and the submission checklist from `docs/BRIEF.md` at the end.
