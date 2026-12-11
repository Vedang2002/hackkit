---
name: status
description: 3-hourly team status - what is merged, deployed and working vs the plan and the playbook gates, what to cut, who does what next.
---

1. Read `docs/TIMELINE.md` (which milestone is next, minutes left until it), `docs/PLAYBOOK.md` (that phase's gate), `docs/DECISIONS.md` (plan), `git log --oneline -30`, open PRs (`gh pr list` if available).
2. If `APP_URL` is set, check `$APP_URL/api/health` and `$APP_URL/api/summary`.
3. Reply in at most 12 lines:
   - Phase we are in and whether its gate passes (yes/no and why).
   - Done / in progress / not started, per owner.
   - The biggest risk to the demo right now.
   - What to cut, if behind. Be decisive.
   - Next 3 hours: one task per person.
Extra: $ARGUMENTS
