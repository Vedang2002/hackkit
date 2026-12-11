# BRIEF: Reonic track, "Site Visit Copilot" (CSEE x OpenAI Hackathon, Munich, 11–13 Dec 2026)

Sources in `brief/`: `CONTEXT.md` (full challenge brief), `Reonic CSEE x OpenAI Hackathon 2026 final 1.pdf` ("deck"), `Reonic_CSEE_OpenAI_2026_Site_Visit_Copilot_OnePager.pdf` ("one-pager"), `data_reonic_.zip` (original data archive), `event_page.txt`, plus the CSEE schedule slide shown at kickoff ("CSEE slide").
Data for the app is unpacked in `data/` (git-ignored, see data table).

## One line
Build a copilot that turns the unsorted photos and the transcript (or voice note) of a home site visit into a filled-out Reonic installer checklist: every answer with its evidence, photos in the right upload slots, and flags for what's missing, conflicting or easy to overlook. Submission Sat 12 Dec 23:59.

## Customer / user
- **Consultant**: "The person from the installer who visits the home, often a sales rep or technician." Fills the checklist after the visit. (CONTEXT.md §2)
- **Planner**: "The person who designs the system and writes the offer, usually in the office." Reads the checklist and must trust it. (CONTEXT.md §2)
- **Installer**: "A company that sells, plans and installs energy systems. Reonic's customers." **Homeowner** = end customer. (CONTEXT.md §2)
- The pain: "Filling out that checklist by hand is slow, and important things get missed: an outdated meter cabinet, an asbestos roof, a photo nobody took." (CONTEXT.md §1)
- Why it matters (CONTEXT.md §3): "Installer capacity is the bottleneck of the energy transition, not demand. Every hour spent on paperwork or a second visit is an hour not spent installing." / "An outdated meter cabinet or an asbestos roof discovered on installation day means extra cost, delays and an unhappy customer." / "Expert knowledge doesn't scale. Experienced consultants know what to photograph and what to look for. New ones don't yet."
- "30 % of an installer's day goes to the actual job. The rest is spent in the back office." (deck p.2)
- Product stance: "Understand your customer inside out and make it as easy to use as possible. → Be voice-based." (deck p.5)
- UI words to use: visit, checklist, photos, upload slot, evidence, filled / missing / conflict / needs human, consultant, planner, homeowner, meter cabinet, service connection box, roof tile, heat pump location.

## What we must hand in
"Submit: 1. A working demo that runs end to end, ideally with a short recording as a fallback 2. Your code (e.g. a GitHub link) with a README on setup, pipeline design and known limitations 3. A short pitch deck: problem, solution, how you tested it, value for installers" (CONTEXT.md §10)

| Item | Format | Deadline | Owner |
|---|---|---|---|
| Working demo, end to end | Deployed URL | Sat 12 Dec 23:59 | |
| Demo video ("short recording as a fallback"; deck p.10 calls it "Your demo video") | ~5 min, follows their 4-step story | Sat 12 Dec 23:59 | |
| Code | GitHub link | Sat 12 Dec 23:59 | |
| README | "setup, pipeline design and known limitations" + where test data came from ("Can we use public images? … Mention it in your README") | Sat 12 Dec 23:59 | |
| Langfuse side challenge: 1-min recording | video: how Langfuse traces/evals helped us find and fix a failure | Sat 12 Dec 23:59 (assumed, ask) | |
| Short pitch deck | "problem, solution, how you tested it, value for installers" | Sat 12 Dec 23:59 | |
| Finalist pitch (only if selected) | live, on stage | Sun 13 Dec ("Finalist pitches: Sunday afternoon", CONTEXT.md; CSEE slide: "First judging round" until 12:00, "Winners announced" 12:30) | |

**Submission channel is NOT stated anywhere** (form? Devpost? Discord?). No "no commits after" rule stated. → Open question #1.

## Hard rules
- "Signature: Signature by a person → Leave empty. A human signs." (CONTEXT.md §5); type file: "A signature, given by a person on the device. Never derived from collected data." (`checklist.types.ts`)
- "Radio: Pick one option, or leave it empty if unknown" (CONTEXT.md §5). "Flag, don't invent. Main fuse behind a closed cover? Flag the gap, don't guess." (deck p.7)
- "Use the provided data only for this hackathon." (CONTEXT.md §11) → data stays out of the public repo (already git-ignored).
- "Can we use public images? Only if you're allowed to. Mention it in your README." (CONTEXT.md §11)
- "Don't over-invest in infrastructure. A simple solution that runs beats a complex one that doesn't." (CONTEXT.md §11)
- "Any approach is fine: your own models, APIs, open-source tools." (CONTEXT.md §11)
- "Vision, speech and reasoning in separate steps, not one giant prompt." (deck p.8)
- Minimum (CONTEXT.md §7): "1. Fill out the example checklist from photos and a transcript: choice fields, free text, and photos sorted into the right image slots. 2. Show the evidence for every answer. 3. Flag gaps and conflicts: missing photos, missing information, photo vs. conversation disagreements, and things a consultant might overlook (outdated meter cabinet, asbestos). 4. Let the user refine it: correct a field or add a photo, and the checklist updates."
- Kit rule: nothing challenge-specific hardcoded in Python. Read item ids/options from the checklist JSON at runtime ("Any checklist" is a stretch goal, so this also scores).

## Judging criteria → what wins each
"There is no hidden test set. We judge what we see." (CONTEXT.md §9). No weights given; Technical depth is listed first everywhere.

| Criterion | Weight | What "strong" looks like (their words) | Weak looks like | Our plan |
|---|---|---|---|---|
| Technical depth | ? (first) | "A thoughtful design (e.g. separate steps for sorting photos, extracting facts, cross-checking sources, grounding answers in evidence) beats one giant prompt. How did you test it, e.g. with your own generated test cases?" | one giant prompt, no tests | Pipeline: photo triage (quality + category) → slot assignment → per-photo fact extraction → transcript fact extraction (with speaker roles) → cross-check → fill per item from checklist JSON → flagger. Every step traced. Own generated visits with expected answers + a scored match report. |
| User fit | ? | "Does it work for the consultant and the planner? Can they see where answers come from, correct them, and trust the result?" | answers without sources, no edit | Each item: value, status chip, confidence, clickable evidence (photo thumbnail / transcript quote + timestamp). Edit a field or drop a photo → only affected items re-run. |
| Business impact | ? | "Is the value clear, e.g. time saved per visit, fewer second visits, fewer surprises on installation day?" | vague "saves time" | Measure our time-to-filled-checklist vs. manual; count caught surprises (meter cabinet, asbestos, missing photo). Ask a Reonic expert for minutes per manual checklist and second-visit rate; source every number. |
| Execution & demo | ? | "Does it work end to end? Are the results visibly right, e.g. does it spot the asbestos roof and the old meter cabinet?" | breaks live, wrong answers | Deployed; the 4-step demo runs on a prepared visit that contains an asbestos roof, an old meter cabinet, a photo-vs-talk conflict and a missing photo. |

The 5-minute demo they want (CONTEXT.md §9): "1. A visit happens: photos and a transcript or voice note go in. 2. The checklist fills itself: answers with evidence, photos in the right slots. 3. Gaps and conflicts: something is missing or contradictory, the system flags it, the user fixes it, the checklist updates. 4. How you know it works: your own test cases, edge cases, and where it still fails."

## Data and APIs we get
No API from Reonic, no auth. Everything is local files. LLM provider is ours to choose (OpenAI is lead partner; Langfuse is technology partner for tracing).

| Source | Path / endpoint | Format | Messy? | Notes |
|---|---|---|---|---|
| Checklist types | `data/checklist/checklist.types.ts` | TypeScript | no | Checklist → blocks → segments → items. Item types: Checkbox, Radio, Image (upload slots = `parts`, each with `required`, `maxAttachments`), Freetext, Signature, Title, Description, + display-only PlannedLayout/Datasheets/ComponentList/CircuitPlan. `conditionalAction` shows/hides blocks/segments/items based on an earlier part being filled. CONTEXT.md calls this `schema.json`: same thing, different name. |
| Example checklist | `data/checklist/examples/checklist.example.en.json` | JSON, type `h360Offer` | **yes** | 4 blocks: PV, Heat pump, and **two blocks both named "Step 1 - Grid operator registration"** (PV system / Heat pump). Many repeated item titles (date of birth, meter number, "Signature" twice in one segment) → **key everything by `id`, never by title**. 20 Radio, 16 Freetext, 16 Image items (18 slots), 3 Checkbox, 7 Signature. "§ 14a EnWG" has a broken character encoding. No conditions used in this example, but the type allows them. Includes a "Photo quality check" Checkbox (reflections, brightness, fingers, angles). |
| Transcripts | `data/transcripts/transcript-{1,2,3}.json` | JSON `{meetingName, segments:[{timeSeconds, speaker, text}]}` | **yes** | ~29 min each, 292–334 segments. Speakers are "Speaker 1..4", unnamed; T2 has 4 speakers (homeowner, partner/son). Lots of small talk. Fictional. |
| Photos | `data/images/*.jpeg` (48) | JPEG, ~0.6–1.2 MB | **yes** | "AI-generated, covering … roofs, roof tiles, meter cabinets, meters, house connection boxes, heating systems, heat pump locations, wall openings. They include variants (old vs. new), hidden or missing details and bad photos." (CONTEXT.md §4). Seen: old beaver-tail roof; blurry house with finger + sun glare. |
| Our own test visits | to build | photos + transcript + expected filled checklist | n/a | "Teams that do this well will stand out." (CONTEXT.md §4) |

Suggested output per item (CONTEXT.md §6, "not mandatory"): `value`, `status` (filled / missing / conflict / needs human), `evidence` (`{type: photo, file}` or `{type: transcript, segment, quote}`), `confidence`, `note`; plus a `flags` list with `level` and `text`.

## Traps and hidden things to look for
- **Photo file names are meaningless.** CONTEXT.md says "File names describe what is in each photo", but the actual files are `Gemini_Generated_Image_<random>.jpeg`. Vision must classify them; we label them ourselves for tests.
- **Photos and transcripts are not from the same visits**: "they don't form complete site visits" (CONTEXT.md §4). The demo visit must be one we assemble, with answers we decide in advance.
- **Things planted in the transcripts** (from a keyword scan, to be confirmed by reading):
  - T1 seg 211–212: homeowner "They're beaver tails, I think." → consultant "No, those aren't beaver tails … These are concrete, Frankfurt pan tiles." Homeowner statement is wrong; the latest expert statement / photo wins.
  - T1 seg 156: "this whole cabinet has to go. No room for the PV, old fuses" → meter cabinet replacement = Yes + high flag.
  - T1 seg 162: "the main fuse box … I'll take a picture of that closed." → main fuse rating unknown: flag, don't guess.
  - T1 seg 204: "Oh, wait, that's your house? I planned it on the neighbour's roof." → statements may refer to the wrong building.
  - T1 seg 306–309 and T2 seg 152: talk about **other properties** (a rented 4-unit house with oil heating; "other buildings … There are tanks there"). Don't fill this house's checklist from them.
  - T1 seg 113–116: hot water from a 160 l tank **and** an instantaneous heater in the attic shower → Checkbox gets both.
  - T2 seg 63–64: dormers are beaver tails, main roof Frankfurt pans → single-choice Radio can't hold both: needs human / note.
  - T2 seg 83–86: son's balcony kit (2×400 W, 800 W inverter) → "Existing PV system (incl. balcony solar)" = Yes.
  - T2 seg 13/70, T3 seg 26–28: existing solar thermal → Yes + photo slot required.
  - T3 seg 166–169: 3.60 m to the neighbour's kitchen window → "< 5 m" (noise flag). T3 seg 70: narrowest passage 71 cm (freetext). T3 seg 57: PV "Maybe next year, maybe not at all". T3 seg 246: neighbour's friend "has an offer apparently" → competing offer is *not* clearly received.
  - All three: consultant asks for date of birth → personal data; show it, but it's fictional.
- **Domain must-flags** (CONTEXT.md §8): old meter cabinet ("wooden board, screw-in fuses, no free meter space") = "one of the most expensive surprises"; "Old corrugated fibre cement roofs may contain asbestos. Always flag them."; main fuse often "behind a closed cover"; no hot water tank → heat pump needs a new tank; narrow doors/steep stairs block the indoor unit; outdoor unit needs distance to neighbours; roof obstacles (chimney, skylight, dormer, dish); existing PV / solar thermal / wallbox change the plan.
- "Homeowners' statements are often rough or wrong. A photo usually beats a spoken guess, but a photo can also be misleading or show only part of the picture." (CONTEXT.md §8) → show both sources on a conflict; don't silently pick.
- Duplicate block names and item titles in the example checklist (see data table).
- "Signatures stay empty": auto-filling one looks careless.
- Deadline conflict: CONTEXT.md says "Build: Friday 11 December → Sunday 13 December 2026 (submission deadline). Exact times will be announced by the organizers on site." The CSEE slide (on site, later) says "23:59 Submission deadline" on Saturday. Treat **Sat 23:59** as binding.

## Side challenge: Langfuse "Best use of observability and evals"
Source: `brief/Langfuse at the CSEE x OpenAI hackathon.pdf` + Langfuse's Discord post.
- Judged on: "01 Fit to your problem: How much it addresses a problem in your specific solution" and "02 Real improvement: How well you used it to improve your overall application or UX".
- Hand-in: "Share us a 1 minute recording of how you used Langfuse to understand what your agents are doing, to check cost, to catch a failure in your agent traces, or similar". Prizes: "Stay tuned".
- Angles they suggest: make it cheaper (cost per step), check quality (score outputs), catch failures at scale (LLM-as-judge), let an agent inspect traces, "Test 50 real cases".
- Our fit: Visit Lab = a Langfuse dataset of generated site visits; every pipeline step is a traced observation; per-field accuracy as scores; show one failure we found in a trace and fixed (before/after score). Cost per visit from traces goes on the business slide.
- Contact: Annabell Schäfer (Applied AI, Langfuse), on site Fri afternoon and Sat ~10:00–12:00.

## Open questions (ask mentors / customer)
1. **Submission:** where and how (form, Devpost, Discord)? Is it Sat 23:59 (CSEE slide) or Sunday (CONTEXT.md)? Video length limit? Must the repo be public, given "use the provided data only for this hackathon"? Any no-commits-after rule?
2. **Output:** does the result need to be the Reonic checklist JSON (importable, keyed by item/part id), or is our UI with the suggested JSON format enough? What counts as "not applicable" vs. "missing"?
3. **Conflicts:** when a Radio has two true answers (T2: beaver-tail dormers, Frankfurt-pan main roof), what does a planner want: the dominant surface, "Other" + note, or "needs human"?
4. **Business numbers:** how long does a consultant spend filling the checklist today, how often is a second visit needed, and what does a missed meter cabinet / asbestos roof cost? (For the impact slide, with a Reonic name as source.)
5. **Finalists and models:** how are finalists picked and how long is the Sunday pitch? Are there OpenAI credits / required models, and is Langfuse tracing scored?

## Timeline
Full plan with gates: `docs/TIMELINE.md` (that file wins if the two differ). We freeze at 21:00, earlier than the latest possible freeze (22:29, 90 min before the deadline).

| Time | Milestone |
|---|---|
| Fri 11 Dec 20:00 | Thin slice live: example checklist filled from photos + one transcript, with evidence |
| Sat 12 Dec 14:10 | Flags + correct/add-photo updates + own test visits scored |
| Sat 12 Dec 21:00 | Feature freeze |
| Sat 12 Dec 23:00 | Submit (own target) |
| **Sat 12 Dec 23:59** | **Submission deadline** (CSEE slide) |
| Sun 13 Dec ≤12:00 | First judging round; 12:30 winners announced; finalist pitches per CONTEXT.md "Sunday afternoon" |
