---
name: ingest
description: Read every file in brief/ and write docs/BRIEF.md (problem, deliverables, rules, judging map, data map, traps, open questions). Run once at kickoff and again when new challenge material arrives.
---

1. List every file in `brief/`. Read each one fully (PDFs page by page, slides included, images looked at). Do not skim.
2. Overwrite `docs/BRIEF.md`, keeping its section headings. Fill every section:
   - Quote the organisers' own words for rules, deliverables, deadlines and judging criteria, with the source file name.
   - Hand-in: HOW to submit (form, repo, email), what format (deck sections, public repo, video), "no commits after" rules, and the exact deadline. If the material doesn't say, put it first under open questions: ask the organisers at kickoff. Event pages and organisers have disagreed by 15 minutes before.
   - Judging table: for each criterion, their definition of strong vs weak, and a one-line plan for us.
   - Data table: every data source, endpoint, auth, format. Flag anything described as messy, live-changing, or hiding something.
   - Traps: anything that disqualifies, voids a run, or is a hint ("things hidden in the data", "nothing hardcoded", "live demo required").
   - Open questions: the 5 questions whose answers would most change what we build.
   - Timeline: from now to submission, with a feature freeze 90 minutes before the deadline.
3. If the brief includes an API, fill `.env` keys it needs into `.env.example` (names only, no values) and note how to get them.
4. Reply in chat with: the problem in one line, the 3 things that decide the score, the hard deadline, and anything that needs a human decision now. Nothing else.

Extra input from the user: $ARGUMENTS
