---
name: pitch
description: Draft the pitch storyline, demo script and slide-by-slide deck outline from what we actually built and learned. Every number gets a source.
---

Read `docs/BRIEF.md` (judging criteria and demo format), `docs/DECISIONS.md`, `docs/INTERVIEWS.md`, and check what the running app actually shows (`/api/summary`, the trace).

Write `docs/PITCH.md`:
- Storyline beats fitted to the demo time limit in the brief. Problem understood in 30 seconds. Demo starts early.
- At least one real quote from `docs/INTERVIEWS.md` with the person's name. Never invent a quote or attribute brief text to an interview.
- Numbers table: every number we will say, with its source (file, interview, or ASSUMPTION). Flag any number that depends on an assumption.
- Demo script: time, click, line. Include what to do if the live demo fails.
- Slide outline: one message per slide, max slides = minutes × 1.5, backups after the closing slide.
- Deck style: one palette and background for the whole deck; every chart has labelled axes with units; headlines in plain words as the team would say them (no slogans, no "It's not X, it's Y"); detail goes into speaker notes.
- Demo: if the agent takes more than ~30 s, run the demo question before going on stage and show the finished trace.

Then reply with the 3 weakest points of the pitch as a judge would see them. Extra input: $ARGUMENTS
