---
name: log
description: Quickly log a decision, assumption, interview note or finding into the right docs file without breaking flow. Usage - /log decision|assumption|not-doing|interview|number <text>
---

Input: $ARGUMENTS

1. Work out the type from the first word (decision, assumption, not-doing, interview, number). If unclear, infer from the text.
2. Write it with the current time (HH:MM) and the user's name if known:
   - decision / assumption / not-doing → top of `docs/DECISIONS.md` in its format.
   - interview → `docs/INTERVIEWS.md` (who, what they said verbatim, what we change).
   - number → the "Numbers we claim" table in `docs/PITCH.md`, with its source.
3. Do not rewrite anything else. Commit only that file with message `log: <type>`. Reply in one line.
