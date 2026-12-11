---
name: polish
description: Review and fix the UI for taste before the demo - one clear recommendation per screen, consistent design, good wording, defaults, empty and error states, the moment a human decides.
---

Look at every page in `app/static/` (or the frontend in use) and the demo script in `docs/PITCH.md`.

Judge it as a stressed customer with 10 minutes:
- Does each screen lead with the answer (one number or one recommendation), then the evidence?
- Is the human decision one obvious click, with who signs and what it costs shown next to it?
- One design language: same spacing, type scale, colours, button styles; no default-looking components next to custom ones.
- Wording in the customer's language, not ours (no "run", "tool_call", "payload" on the demo path).
- Empty, loading and error states exist and look intentional.
- Works at the projector resolution (1280×720) and zoom 125%.

Fix the issues directly on a branch, smallest changes first, without touching the demo path's behaviour. Then list what you changed and what still looks weak. Extra: $ARGUMENTS
