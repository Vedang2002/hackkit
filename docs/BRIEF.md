# BRIEF — Reonic track: Site Visit Copilot (CSEE x OpenAI Hackathon 2026, Munich)

Written by `/ingest`, Fri 11 Dec 18:35, from `brief/2026_12_11_munich_csse_Hackathon/`.
Sources: **C** = `CONTEXT.md` · **O** = one-pager PDF · **S** = slide deck PDF (12 pages) · **D** = `data_reonic_big_hack/`.
Where sources disagree on deliverables, **C §10 wins** (team decision, 18:30).

## One line
Build a copilot that takes the unsorted photos and the conversation (transcript or voice note) from a home visit and fills out the installer's Reonic checklist, with evidence for every answer and flags for what is missing, contradictory or easy to overlook. Hand in by **Sat 12 Dec 23:59**.

## Customer / user
- **Installer**: "A company that sells, plans and installs energy systems. Reonic's customers." (C §2)
- **Consultant**: "The person from the installer who visits the home, often a sales rep or technician." Takes the photos, talks to the homeowner, fills the checklist. (C §2)
- **Planner**: "The person who designs the system and writes the offer, usually in the office." Works from the checklist. (C §2)
- **Homeowner**: the installer's end customer.
- Pain: "Filling out that checklist by hand is slow, and important things get missed: an outdated meter cabinet, an asbestos roof, a photo nobody took." (C §1)
- Why it matters: "Installer capacity is the bottleneck of the energy transition, not demand." · "Missed details are expensive." · "Expert knowledge doesn't scale." (C §3)
- Reonic's own numbers: "30 % of an installer's day goes to the actual job"; with Reonic "90 %" (S p.2). 4,000+ installer companies, 10k+ users (S p.4).
- Sponsor signal: "Understand your customer inside out and make it as easy to use as possible. → Be voice-based." (S p.5)

## What we must hand in
Source: C §10. HOW to submit (form, platform, email) is **not stated anywhere**: open question 1.

| Item | Format | Deadline | Owner |
|---|---|---|---|
| Working demo | "runs end to end, ideally with a short recording as a fallback" (C §10). S p.9–10 call it "your demo video". | Sat 12 Dec 23:59 | |
| Code | "e.g. a GitHub link", with a README on "setup, pipeline design and known limitations" | Sat 12 Dec 23:59 | |
| Pitch deck | short: "problem, solution, how you tested it, value for installers" | Sat 12 Dec 23:59 | |
| Finalist pitch | Sunday afternoon; "On Sunday we pick the track winner together with the jury" (S p.10) | Sun 13 Dec | |

## Hard rules
- "Use the provided data only for this hackathon." (C §11)
- Public images "only if you're allowed to. Mention it in your README." (C §11)
- Signatures stay empty: "Leave empty. A human signs." (C §5) · "Never derived from collected data." (D `checklist.types.ts`)
- "Flag, don't invent. Main fuse behind a closed cover? Flag the gap, don't guess." (S p.7) · "gaps must be flagged, not invented" (O)
- "Any approach is fine: your own models, APIs, open-source tools." · "Don't over-invest in infrastructure. A simple solution that runs beats a complex one that doesn't." (C §11)
- Generating our own photos and transcripts: "Yes, please do. That's how you build test cases." (C §11)

## The task in their words
**Input per site visit** (C §6): photos ("unsorted, any angle, any quality") · meeting transcript, "and optionally a voice note the consultant records on site" · the checklist to fill out.

**Output** (C §6): the filled checklist. For every item: **value** (selected option(s), text, or assigned photos) · **status** (`filled`, `missing`, `conflict`, `needs human`) · **evidence** (which photo or transcript segment) · **confidence** (recommended). Plus a short list of **flags** with a level. Their JSON format is "not mandatory".

**Item types** (C §5): `Title`, `Description` → nothing · `Radio` → one option "or leave it empty if unknown" · `Checkbox` → all that apply · `Freetext` → short answer · `Image` → assign matching photos · `Signature` → leave empty.

**Minimum** (C §7): 1. fill the example checklist (choice fields, free text, photos into the right slots) · 2. show the evidence for every answer · 3. flag gaps and conflicts (missing photos, missing info, photo vs conversation, overlooked issues) · 4. "Let the user refine it: correct a field or add a photo, and the checklist updates."

**Stretch** (C §7): photo quality check (blur, reflections, fingers; "The example checklist even has an item for this") · voice notes on site with speech-to-text · more sources such as emails · ask the homeowner for what's missing (message or call) · any checklist built from the same blocks.

## Judging criteria → what wins each
"There is no hidden test set. We judge what we see." (C §9). No weights given. "Our plan" is a draft until `/scope`.

| Criterion | Weight | What "strong" looks like (their words) | Our plan |
|---|---|---|---|
| Technical depth | not given | "A thoughtful design (e.g. separate steps for sorting photos, extracting facts, cross-checking sources, grounding answers in evidence) beats one giant prompt. How did you test it, e.g. with your own generated test cases?" (C §9) · "Vision, speech and reasoning in separate steps" (S p.8) | Visible separate pipeline stages with a trace; our own test visits with known answers and a score |
| User fit | not given | "Does it work for the consultant and the planner? Can they see where answers come from, correct them, and trust the result?" (C §9) | Every answer shows its photo or quote; one-step correction, by voice or click |
| Business impact | not given | "time saved per visit, fewer second visits, fewer surprises on installation day" (C §9) | Sourced numbers only; ask a Reonic expert for minutes per checklist and second-visit rate |
| Execution and demo | not given | "Does it work end to end? Are the results visibly right, e.g. does it spot the asbestos roof and the old meter cabinet?" (C §9) | Demo visit that contains the asbestos roof, the old cabinet, one conflict, one missing photo |

**The 5-minute demo they want** (C §9, S p.9): 1. a visit happens (photos + transcript or voice note go in) · 2. the checklist fills itself (answers with evidence, photos in the right slots) · 3. gaps and conflicts (flagged, fixed by the user, checklist updates) · 4. how you know it works ("Your own test cases, edge cases, and where it still fails": S p.9 shows "Your test visit: Match · Blurry photo: Flagged · Known weak spot: Fails").

## Data and APIs we get
No API, no auth. All files under `brief/2026_12_11_munich_csse_Hackathon/data_reonic_big_hack/`. English, fictional.

| Source | Path / endpoint | Format | Messy? | Notes |
|---|---|---|---|---|
| Checklist types | `checklist.types.ts` | TypeScript types | no | Tree: Checklist → Block → Segment → Item → parts. Defines `conditionalAction` (show/hide on an earlier answer), `required`, `maxAttachments`, `allowedAttachmentType`. |
| Example checklist | `checklist.example.en.json` | JSON, empty template | no | Type `h360Offer`. 4 blocks (PV · Heat pump · Step 1 Grid operator registration ×2, same name), 9 segments, 76 items: 20 Radio, 16 Freetext, 3 Checkbox, 16 Image (18 slots), 7 Signature, 12 Title, 2 Description. Items and options are identified by **UUID**. This example uses no `conditionalAction`. |
| Transcripts | `transcript-1.json`, `-2`, `-3` | `{meetingName, segments[{timeSeconds, speaker, text}]}` | **yes** | ~29 min each, 292–334 segments. Speakers are "Speaker 1..4", unnamed. Small talk, interruptions, self-corrections. |
| Photos | `Hackathon Images/*.jpeg` | 48 JPEG, 1408×768 (3 portrait) | **yes** | AI-generated. **File names are opaque** (`Gemini_Generated_Image_<id>`), so no labels (C §4 says names describe the content; they do not). No EXIF. |

- "The photos and transcripts are **not linked to each other**: they show you what the data looks like, but they don't form complete site visits." (C §4) → we must build complete test visits ourselves.
- C §4 describes a different folder layout (`checklist/schema.json`, `examples/`, `images/`, `transcripts/`, "~40" photos). The real zip is flat; the "schema" is the `.ts` file.
- C §6's sample output uses slug keys (`roof_tile_type`); the real checklist has UUIDs only.

## Traps and hidden things to look for
From the brief:
- "One giant prompt" loses (C §9, O, S p.8, S p.9).
- Guessing loses: closed cover over the main fuse → flag, don't guess (S p.7).
- Photo vs conversation: "Homeowner: 'a small heater under the sink'. Photo: a tank." (S p.7) · "A photo usually beats a spoken guess, but a photo can also be misleading or show only part of the picture." (C §8)
- Always flag: old meter cabinet ("wooden board, screw-in fuses, no free meter space") and "Old corrugated fibre cement roofs may contain asbestos. Always flag them." (C §8)
- Photos include "variants (old vs. new), hidden or missing details and bad photos" (C §4).
- Step 4 of the demo asks for failures too: showing "where it still fails" is scored, hiding it is not.

Found in the transcripts (T1–T3; numbers are 0-based segment indexes):
- Homeowner estimate vs measurement: T2 neighbour "Ten, twelve metres?" (200) → "Seven forty" (202) · T3 "Six metres at least" (167) → "Three sixty" (169) · T3 door "about eighty" (66) → "Seventy-one" (68).
- Answer changes later: T1 timing "as soon as possible" (12) → "four, five, six months from now. Not before." (294) · T2 "As soon as possible" (312) → "Two, three months from now" (315) · T3 pitch "forty degrees, I think" (187) → roofer's invoice "Thirty-five degrees. Not forty." (285).
- Homeowner wrong, consultant corrects: T1 tiles "beaver tails, I think" (211) → "Frankfurt pan tiles" (212) · T1 active meters "Just the one" (147) → "two active meters" (150).
- Forgotten fact: T2 existing PV "No, nothing" (82) → son's balcony kit, 2 × 400 W, 2024 (83–90), confirmed by a 2.8.0 reading of 112 kWh (124).
- A voice that is not the homeowner: T2 "Speaker 4" (41–43) is a customer testimonial video the consultant plays.
- Never answered, must stay missing: T2 date of birth ("I'll send you a form", 321) · T2 control box connection ("our electrician decides that on site", 136) · meter cabinet number (not said in any transcript).
- Fits no option: T3 "mid-terrace house" (208) is not in the Property type list · T3 customer does not want PV now (57), yet the PV block has required items.
- Mixed answer: T2 dormers beaver tail, main roof Frankfurt pan (63–64) · T1 hot water = 160 l tank **and** an instantaneous heater in the attic (114–116).
- Spoken digit by digit: meter numbers and readings (T1 151–155, T2 118–121, T3 126).
- Noise that must not become a fact: T1 a second rented property (306–309) · T1 brother's offer for another house (268) · T3 slip "My heat pump... sorry, my oil heating" (24) · T3 "Thirty-five hundred. No... two thousand five hundred" (199).

Seen in the photos (thumbnail pass, to be verified at full size): corrugated fibre-cement roof · half-timbered house (heritage?) · several old cabinets with screw fuses on wood · finger + glare + blur shot · meter with flash glare on the display · dark shot of a closed connection box · existing PV, solar thermal, existing wallbox · tree shading a roof · flat gravel roof · combi boiler without a tank · two photos of the same meter reading. Not spotted: a heating nameplate close-up, a power of attorney.

## Open questions (ask mentors / customer)
1. **How exactly do we hand in** (platform, form, links), must the repo be public, and is there a video length limit? Not in C, O or S.
2. **Is pre-built boilerplate allowed?** We build on a generic starter kit. Not asked yet (Harisankar asks).
3. Is the demo judged from the video, live on Sunday, or both? (C §10: working demo + recording as fallback; S p.9–10: demo video.)
4. Business numbers from Reonic: minutes to fill a checklist today, share of visits needing a second visit, cost of a surprise meter-cabinet replacement.
5. For "any checklist": will the jury try a different checklist, and should `conditionalAction` be honoured? When a required item has no answer (e.g. meter cabinet number), do they expect "missing", "not applicable", or a follow-up to the homeowner?

## Timeline
Clock times and gates: `docs/TIMELINE.md`.

| Time | Milestone |
|---|---|
| Fri 11 Dec 14:00 | Build starts (S p.10) |
| Fri 11 Dec 18:30 | Brief ingested; we start |
| **Sat 12 Dec 23:59** | **Submission deadline** (confirmed by Harisankar; S p.10) |
| Sun 13 Dec, afternoon | Finalist pitches (C §10) |
