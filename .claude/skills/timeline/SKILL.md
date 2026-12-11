---
name: timeline
description: Generate docs/TIMELINE.md with real clock times for this hackathon's length (any length, 2 h to 3 days). Run at kickoff right after /ingest, and again if the deadline moves.
---

Input: $ARGUMENTS (e.g. "10:00 to 16:00, 3 min pitch" or "Sat 18:00 to Mon 12:00, 5 min pitch, no mentors").

1. Work out start, deadline (the SUBMISSION deadline, not the demo time), pitch length and whether interviews/mentors exist. Use `docs/BRIEF.md` for anything not in the input. If the deadline is unknown, ask once; do not guess.
2. Run: `python scripts/timeline.py --start "YYYY-MM-DD HH:MM" --end "YYYY-MM-DD HH:MM" --pitch <min>` (add `--no-interviews` if there are none, `--no-sleep` if the team will not sleep). On Windows use `python` or `.venv\Scripts\python`; on macOS/Linux `python3`.
3. If the brief has fixed slots (interview blocks, check-ins, demo times, a required intermediate submission), add them as rows to `docs/TIMELINE.md` in time order, marked **(fixed)**.
4. Commit `docs/TIMELINE.md`. Reply with the 4 times everyone must remember: thin slice live, feature freeze, submit, stage time.
