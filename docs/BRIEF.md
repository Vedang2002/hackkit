# BRIEF: Reonic track, "Site Visit Copilot" (CSEE x OpenAI Hackathon, Munich, 11–13 Dec 2026)

Sources: `Reonic CSEE x OpenAI Hackathon 2026 final 1.pdf` (kickoff deck, "deck"), `Reonic_CSEE_OpenAI_2026_Site_Visit_Copilot_OnePager.pdf` ("one-pager"), `brief/event_page.txt`.
NOTE: the two PDFs were shared in chat, not yet saved in `brief/`. Drop them there. `CONTEXT.md`, `checklist.types.ts`, the example checklist JSON, transcripts and photos are **not in our hands yet**.

## One line
Build a copilot that turns the photos and conversation from a home site visit into a filled-out Reonic installer checklist, with evidence for every answer and flags for what's missing, conflicting or easy to overlook. Demo due Sat 12 Dec 23:59.

## Customer / user
- **The installer** (solar / battery / heat pump / wallbox) who does the home visit, then fills the checklist by hand. Downstream: **planners** who design the system from it.
- "Filling out the checklist by hand after a visit is slow, and important things slip through: an outdated meter cabinet, an asbestos roof, a photo nobody took." (one-pager)
- "30 % of an installer's day goes to the actual job. The rest is spent in the back office." (deck p.2)
- The checklist: "the form an installer fills out in Reonic after visiting a home: customer wishes, building and scaffolding, roof, meter cabinet, heating, where a heat pump could go, data for the grid operator. Planners design the solar, battery and heat pump system from it." (one-pager)
- Reonic's product stance: "Understand your customer inside out and make it as easy to use as possible. → Be voice-based." (deck p.5)
- Customer words to use in UI: checklist, visit, photos, slots, evidence, filled / conflict / missing, meter cabinet, roof, heating, homeowner, installer, planner.

## What we must hand in
| Item | Format | Deadline | Owner |
|---|---|---|---|
| Demo video | "Your demo video" (deck p.10); "THE 5-MINUTE DEMO WE WANT TO SEE" (one-pager) → ~5 min video following their 4-step story | Sat 12 Dec 23:59 ("Submission", deck p.10; "Demos are due at 23:59", event page) | |
| Working demo | "Submit a working demo" (one-pager) | same | |
| Code with README | "code with README" (one-pager) → repo | same | |
| Short pitch deck | "a short pitch deck" (one-pager) | same | |
| Stage demo (finalists) | "On Sunday we pick the track winner together with the jury." (deck p.10) | Sun 13 Dec | |

**How/where to submit: NOT STATED.** Channel (form? Devpost? Discord?), repo public vs private, video length limit, "no commits after" rule: all unknown. Ask at kickoff (open question #1).

## Hard rules
- "Signatures stay empty." (one-pager, minimum result): never fill signature fields.
- "Flag, don't invent. Main fuse behind a closed cover? Flag the gap, don't guess." (deck p.7) / "gaps must be flagged, not invented" (one-pager).
- "Vision, speech and reasoning in separate steps, not one giant prompt." (deck p.8). Judged under Technical depth.
- "No real data (GDPR): generate your own test cases." (one-pager). Don't put real people's homes/photos in the repo.
- "Hit the minimum first." (deck p.10)
- Minimum result (one-pager, verbatim):
  1. "Fill out the example checklist from photos and a transcript, with evidence. Signatures stay empty."
  2. "Flag missing photos and info, conflicts, and overlooked issues."
  3. "Correct a field or add a photo, and the checklist updates."
- Kit rules still apply: no challenge facts hardcoded in Python (read the checklist schema from `checklist.types.ts`/JSON at runtime), code counts and models read.

## Judging criteria → what wins each
No weights given. One-pager lists Technical depth first and in bold ("Plus user fit, business impact, and execution and demo").

| Criterion | Weight | What "strong" looks like (their words) | Our plan |
|---|---|---|---|
| Technical depth | ? (listed first) | "A real pipeline, not one giant prompt, and your tests." / "a thought-through pipeline … and how you tested it" | Separate stages: photo classifier → slot assignment, per-photo vision extraction, transcript fact extraction, cross-check, checklist filler, flagger, each traced. An eval set of our own synthetic visits with expected answers and a scored match rate. Weak = one prompt with everything. |
| User fit | ? | "Users see the evidence, correct it and trust it." | Every field shows its source (photo thumbnail / transcript quote + timestamp), status chip Filled / Conflict / Missing, one-click correct, re-run updates dependents. Voice-first input. |
| Business impact | ? | "Time saved per visit, fewer second visits and surprises." | Measure time-to-checklist vs. manual estimate; count caught issues (asbestos, old meter cabinet, missing photo) that would cause a second visit. Every number sourced in PITCH.md. |
| Execution & demo | ? | "Works end to end, and the results are visibly right." | Deployed, the 4-step demo story runs live on their example data without hiccups. |

Demo story they want (deck p.10, one-pager), in this order:
1. "A visit happens: Photos and a transcript or voice note go in."
2. "The checklist fills itself: Answers with evidence, photos in the right slots."
3. "Gaps and conflicts: Flagged, fixed by the user, and the checklist updates."
4. "How you know it works: Your own test cases, edge cases and where it still fails." (example rows: "Your test visit: Match", "Blurry photo: Flagged", "Known weak spot: Fails"). They **want** to see honest failures.

## Data and APIs we get
| Source | Path / endpoint | Format | Messy? | Notes |
|---|---|---|---|---|
| Checklist schema | `checklist.types.ts` | TypeScript types | ? | Defines fields, options, photo upload slots. Parse at runtime, don't hand-copy. |
| Example checklist | JSON | JSON | ? | The checklist to fill (and likely a reference for structure). |
| Meeting transcripts | 3 files, "anonymized", "~30 min each" | text | **Yes**: "small talk, unnamed speakers" | English. Speaker attribution must be inferred. |
| Site visit photos | "AI-generated site visit photos" | images | **Yes**: "Dark basements, odd angles, fingers in the frame" | Unsorted; must be sorted into slots. Quality check is a stretch goal. |
| CONTEXT.md | from Reonic | markdown | n/a | "checklist format, transcripts, stretch goals and domain tips". **Must get this.** |
| Our own test cases | we generate | photos + transcripts/voice notes | n/a | Required to show "how you know it works". |
| APIs | none from Reonic | | | We use our own LLM (OpenAI is lead partner; Langfuse is technology partner for tracing). |

Stretch goals (one-pager): "Photo quality check: blur, reflections, fingers." · "Voice notes on site with speech-to-text." · "More sources such as emails; asking the homeowner for what's missing."

## Traps and hidden things to look for
- **Two sources disagree**: "Homeowner: 'a small heater under the sink'. Photo: a tank." (deck p.7). Expect planted photo-vs-transcript conflicts in the example data; show Conflict, not a silent pick. Their sample output: "Hot water supply: Conflict".
- **Hidden-behind-a-cover gaps**: main fuse not visible → Missing/flag, never a guess. Their sample: "Smart home setting: Missing".
- **Easy-to-overlook issues** are the named wins: outdated meter cabinet, asbestos roof (e.g. corrugated fibre-cement sheets in the photos, deck p.8 shows one), photo nobody took.
- Sample filled value: "Roof tiles: beaver tail: Filled" (deck p.8), so roof tile type is read from photos.
- Messy photos: fingers in frame, glare, dark, odd angles. The quality-check stretch goal fits here.
- Unnamed speakers + small talk in 30-min transcripts: who said it (homeowner vs installer) matters for trust.
- "Signatures stay empty": an easy way to look careless if auto-filled.
- "Build your own test cases": a demo without our own eval set loses the Step 4 / Technical depth points.
- Timing mismatch: deck says submission Sat 23:59; one-pager "TIMING: Fri 11 Dec to Sun 13 Dec". Treat Sat 23:59 as hard.
- Hand-in mismatch: deck asks for "demo video"; one-pager asks for "working demo, code with README, and a short pitch deck". Prepare all four.

## Open questions (ask mentors / customer)
1. **Submission:** where and how (form/Devpost/Discord)? Video length cap (5 min?)? Repo must be public? Any "no commits after 23:59" rule? Is it 23:59 Sat exactly?
2. **Get the data:** where are `CONTEXT.md`, `checklist.types.ts`, example checklist JSON, the 3 transcripts and photos? Is there a ground-truth filled checklist for any transcript to score against?
3. **Output format:** must the result match the Reonic checklist JSON exactly (importable into Reonic), or is a UI view enough? How are photo upload slots identified?
4. **Which conflicts/gaps are planted** in the example data that a winning team should catch? What do installers most often miss that causes second visits (for business-impact numbers: time per manual checklist, second-visit rate)?
5. **Tooling:** is OpenAI API usage required/expected (credits provided?), is Langfuse tracing scored, team size and pre-built code rules?

## Timeline
Full plan with gates: `docs/TIMELINE.md` (that file wins if the two differ).

| Time | Milestone |
|---|---|
| Fri 11 Dec 20:00 | Thin slice live |
| Sat 12 Dec 21:00 | Feature freeze |
| Sat 12 Dec 23:00 | Submit (own target) |
| **Sat 12 Dec 23:59** | **Submission deadline** (CSEE schedule slide + Reonic deck) |
| Sun 13 Dec ≤12:00 | First judging round; 12:30 winners announced |
