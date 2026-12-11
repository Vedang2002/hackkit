---
name: judge-qa
description: Act as the jury - attack our pitch, numbers and demo against the judging criteria and list the questions we will get, with honest answers.
---

Read `docs/BRIEF.md`, `docs/PITCH.md`, `docs/DECISIONS.md`, `docs/INTERVIEWS.md`, and skim the code for anything hardcoded.

Be a skeptical judge from the organising company. Output:
1. Fixes before stage: anything false, unsourced, contradicted by the data, or a quote attributed to the wrong person.
2. The 10 most likely jury questions, ranked by likelihood × damage, grouped by judging criterion. For each: a 2-sentence honest answer using our real numbers, and who on the team answers it.
3. The one question we cannot answer well yet, and the fastest way to fix that.
Extra focus: $ARGUMENTS
