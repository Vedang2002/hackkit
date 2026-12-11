---
name: ship-check
description: Pre-submission checklist - deployed URL works, README, demo video, deck, repo, every hand-in item from the brief. Run 2 hours and 30 minutes before the deadline.
---

1. Read the hand-in list and deadline in `docs/BRIEF.md`.
2. Check each item and report PASS / FAIL / MISSING:
   - Deployed URL responds (`curl -s $APP_URL/api/health`), page loads, a full agent run completes.
   - `main` is green: `make check` passes on a clean checkout.
   - README: what it does, how to run, architecture in 5 lines, deployed URL, demo video link, team.
   - No secrets committed (`git log -p | grep -iE "sk-ant|api_key=|token="` returns nothing real).
   - Repo visibility matches what the organisers require.
   - Demo video exists and is under the length limit.
   - Deck exists, numbers match `docs/PITCH.md`, and it has every section the hand-in asks for (e.g. problem / solution / tech stack).
   - Submission channel and format are known and tested (form link opens, repo URL is public, file types accepted). Unknown = FAIL: ask the organisers now.
   - Every claimed result is reproduced the way the organisers will score it (their settings, their tool), not only our own runs.
3. List what to fix, in order, with owner from `AGENTS.md`. Extra: $ARGUMENTS
