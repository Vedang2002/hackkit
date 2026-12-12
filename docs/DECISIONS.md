# Decisions (newest on top, append-only)

Format: `HH:MM — DECIDED / NOT DOING / ASSUMPTION — what — why — who`

## Sat 01:00–03:30 — overnight integration (one app instead of two)

- 01:00 — DECIDED — the teammate's app and pipeline are the base; our test lab, Langfuse tracing and the landing page move into it — measured on the same 8 held-out generated visits: ours 97.1 %, this pipeline 94.9 % at a tenth of the cost ($0.04 vs $0.46 per visit) and with a finished UI; "about the same → his app stays the base" was the rule agreed beforehand.
- 01:30 — DECIDED — `MODEL_READ` = the main model (`gpt-6.1-terra`) instead of the fast one — Reonic's transcripts: fast model 93.1 % / 88.9 % in two runs, terra 94.9 % / 95.7 %; sol 95.7 % at 5× the price.
- 02:00 — DECIDED — usable photos with glare or blur are named in a "Retake before you leave" flag — the glare trap went 2/7 → 7/7.
- 02:30 — NOT DOING — a reading rule "a choice for one system answers only that system's part" — it removed 3 invented § 14a answers but left the field open in 13 visits whose key expects it in both parts; the generated keys disagree with each other, so the rule was fitting key noise.
- 03:00 — DECIDED — photos go to the model at 1536 px (was 1024) — at 1024 the "35A" print on each fuse was unreadable; 96.2 % → 96.4 % on the generated visits at the same cost.
- 03:00 — DECIDED — spend caps: $20 per hour and $20 per 24 hours across the app and the test lab (`var/spend.log`) — asked for by the team lead.
- 03:30 — ASSUMPTION — the copilot does not clear "main fuse" from a photo of fuses inside the meter cabinet — the main fuse usually sits in the house connection box; to confirm with a Reonic expert.

## 19:00 — PLAN (the direction was given by the team, so `/scope`'s three options are skipped)

**One line:** Talk and snap during the visit; the checklist fills itself with proof, and the copilot tells you what is still missing before you leave the house.
**Demo moment:** a visit with an asbestos-suspect roof, an old meter cabinet, one photo-vs-homeowner conflict and one missing photo goes in; the checklist fills live; the user fixes the conflict by voice and adds the missing photo; the checklist updates.
**Money number:** not known yet. Ask a Reonic expert (BRIEF open question 4). No number goes on a slide until it has a source.

### Pipeline: separate steps, each logged to the trace
1. **Compile checklist**: any checklist JSON → the fields to fill, the photo slots, required flags, show/hide conditions. Nothing about a specific checklist lives in Python.
2. **Read each photo** (vision, one call per photo, in parallel): what it shows, readable text (meter numbers, nameplates), what is hidden or closed. Blur, brightness and glare are measured in Python.
3. **Sort photos into slots**: each photo proposes slots; Python enforces slot limits, groups near-duplicates, lists required slots left empty.
4. **Read the conversation**: who is who (consultant, homeowner, others, played-back media), then statements per checklist segment, each with segment number and exact quote. Python checks every quote really is in the transcript.
5. **Cross-check**: per field, compare what photos say and what was said. Measured beats guessed, a later correction beats the earlier statement, an expert beats a guess. A real photo-vs-conversation disagreement stays a **conflict** for the human.
6. **Validate** (Python): option ids exist, single choice has one answer, hidden fields are skipped, signatures stay empty, required and unanswered = **missing**, low confidence = **needs human**.
7. **Flags**: domain rules live in a knowledge file (meter cabinet, asbestos, main fuse, hot water, access), not in code.
8. **Follow-up**: spoken list of what is still missing while on site; a drafted message to the homeowner that is only sent after a person approves.
9. **Refine**: a correction (click or voice), a new photo or a new voice note re-runs only the affected steps. Human answers are never overwritten.
10. **Score**: our own test visits with expected answers → per-field match table, shown in the app, failures included.

### Contracts, so people can work in parallel
- Visit state: `GET /api/visits/{id}` → `{items: {<itemId>: {value, status, confidence, evidence[], note, source}}, slots, photos, flags, followups, trace}`. The UI reads only this.
- Test visit: `tests/visits/<name>/` with `photos/`, `transcript.json` (Reonic format), `checklist.json`, `expected.json` (`{itemId: value}` plus expected flags).

### Order
- **Thin slice, gate Sat 00:20:** steps 1–6 on one visit, checklist page with evidence, runs locally end to end.
- **Then:** correction and add-photo (9) → flags (7) → voice notes and voice corrections → test visits and score (10) → photo quality → spoken gaps and homeowner message (8) → phone layout polish.
- **Decide at the Sat 12:15 status check:** realtime voice conversation. Only if everything above passes three runs in a row.

### NOT DOING
- Logins, user accounts, multi-tenant anything.
- A real connection to Reonic's product; we read and write the checklist JSON.
- Cloud hosting. The demo runs on the laptop, with a recording as fallback and a tunnel if a phone must reach it.
- A native phone app. One responsive web page.
- Languages other than English.
- Training or fine-tuning our own models.
- Sending anything to a homeowner without a person approving it.
- Video and PDF attachments beyond accepting the file into a slot.

### Tasks (each under 2 h; owners to be filled in once the team is named)
| # | Task | Done when | Owner |
|---|---|---|---|
| A1 | Checklist compiler + visit state + validation | `kit check` covers the example checklist and a second made-up one | |
| A2 | Photo reading + slot sorting | the 48 provided photos land in plausible slots; empty required slots listed | |
| A3 | Conversation reading with verified quotes | transcript 1: tile type, timing and meter traps come out right | |
| A4 | Cross-check + flags | a planted photo-vs-conversation conflict shows as conflict with both sides | |
| A5 | Refine: correct a field, add a photo, voice note, voice correction | each updates the checklist without a full re-run | |
| B1 | 4–6 complete test visits from the provided photos + written transcripts with planted traps | each has `expected.json` | |
| B2 | Scoring run + results table in the app | one command prints matches, misses and wrong answers per visit | |
| C1 | Checklist page: answers, status, evidence, flags, photo slots | works at 1280×720 and on a phone | |
| C2 | Voice button, camera upload, correction UI | usable with one thumb | |
| D1 | Ask organisers: hand-in route, boilerplate allowed, video limit | answers logged here | |
| D2 | Reonic expert talk: time per checklist, second-visit rate, cabinet cost | quotes in `INTERVIEWS.md` | |
| D3 | Deck (problem, solution, how tested, value) + demo recording | by Sat 21:25 | |

Freeze Sat 21:00 · video Sat 21:25 · `/ship-check` Sat 22:05 · submit Sat 23:00.

## Log
00:15 — DECIDED — Anything added can be removed: a photo (in its viewer), the conversation, a note or a message (on the capture page), each with a second tap to confirm. The checklist is then worked out again from what is left without reading anything again; human answers stay. Not while the copilot is reading — a wrong transcript or a junk voice note could not be taken out — Harisankar
00:15 — DECIDED — The fill scene uses the same light colours as the rest of the app — the black page felt like a different product — Harisankar
23:55 — DECIDED — The downloadable result is JSON in the shape CONTEXT.md §6 suggests (`GET /api/visits/{id}/export`): per item value, status, confidence, evidence, note; plus flags. Options and photos by name, the checklist's own item ids as keys. No Excel: the brief asks for none — Harisankar / Devin
23:55 — ASSUMPTION — The meeting transcript is an input we are given (CONTEXT.md §2, §6: Reonic's transcript format), so the app takes it as a file; recording on site is covered by short voice notes (the stretch goal). Recording the whole conversation in the app is not asked for and not built — Devin
23:40 — DECIDED — Voice is transcribed first and shown in an editable bar; nothing is written until the user presses Send (or Enter). After sending, an Undo button takes it back. Words that are not an answer (a question, swearing, someone else talking) change nothing and are not kept — a misheard sentence had been written into "Meter cabinet number" as the user's own answer — Harisankar
23:40 — DECIDED — "Back" in the decision queue returns to the last answer the user gave (in its section, where it can be changed), else one decision back, else to the fill summary; it is never disabled — an answered decision leaves the queue, so there was no way back to it — Harisankar
23:00 — DECIDED — The audit may correct an answer when the cited lines settle it (the distance to the house, not to the fence) instead of only dropping it; an unusable photo stands in a slot only if nothing better is in it; accidental photos go nowhere; an unseen main fuse is a medium flag — found on the first run of our four generated visits (146 of 153) — Devin
23:00 — ASSUMPTION — Test score with the current pipeline: 292 of 294 checks on ten visits (`python scripts/evaluate.py`). Not a clean measure: prompts were adjusted after failures on these same visits, and two photo expectations were widened to what the generated image really shows (petersen 09, schmitz 08). Known misses: the carport photo is filed as a possible outdoor-unit spot (aydin), and "no second meter" is not read as Module 1 (hoffmann) — Devin
23:00 — DECIDED — Generated photos are committed as JPEG, at most 1600 px wide (17 MB for 37 photos); the full-size originals from Gemini (179 MB) stay outside the repo in `var/originals/` — Devin
22:25 — DECIDED — What is said into the orb goes to the field the user is looking at (the open decision, or the selected answer); without a field in view a bare value is never guessed into one — a spoken "35225" had been kept as a note, and a bare number had landed in the date of birth — Harisankar / Devin
22:25 — DECIDED — The orb is tap to start, tap to stop; holding it and letting go still works — hold-to-talk was not discoverable — Harisankar
22:25 — DECIDED — Risks that were only said (an Eternit garage roof, a sealed connection box) are collected in their own pass over each text source and reach the flags with their quote — two of our own test visits showed them missing — Devin
22:25 — DECIDED — Spend guard: `DAILY_USD_CAP=15`, `DAILY_TOKEN_CAP` raised so that the dollar cap is the one that counts. Dollar tracking only began at 21:00, so 7.00 was added to today's counter as an estimate of the earlier spend — Harisankar / Devin
22:25 — DECIDED — Four more test visits written by us (`tests/visits/aydin`, `petersen`, `novak`, `schmitz`): conversations or voice notes plus one image prompt per photo; the photos are generated with the Gemini app, as the organisers' were. Expected answers that depend on a photo are confirmed against the generated image before they count — Harisankar / Devin
22:40 — DECIDED — The capture page leads with the checklist's own photo list: every photo slot with its hint, ticked off as photos arrive (new photos are read and sorted straight away, no answers yet), with "take it again" for bad photos and "is this the right photo?" when a photo placed by hand looks like something else — the consultant should leave the house with every needed photo — Harisankar
22:40 — DECIDED — New step: answers that rest only on what was said are held against what the photos show; a contradiction is never settled by the copilot, it becomes a conflict with both sides — the brief's own example (homeowner: "a small heater under the sink", photo: a tank) slipped through until this step existed — Devin
22:40 — DECIDED — The checklist's own photo-quality item is filled by code from each photo's quality issues; a model only says, once per checklist, which fields are such a check and what each option requires. A photo that measures as blurred is never used as evidence — Devin
22:40 — DECIDED — Asking the homeowner: the copilot drafts the message, the user sends it from their own mail or messenger (copy, mailto, share) and pastes the reply back; nothing leaves the app by itself — matches NOT DOING "sending anything without a person approving it" — Devin
22:40 — ASSUMPTION — Test visits are six (`tests/visits/`): becker, hoffmann, garage, followup (email), wallbox (our own second checklist with show/hide conditions), conflict (photo against homeowner + unusable photo). Scores of becker, hoffmann and garage were measured before the last three changes above and must be re-run — today's token cap was reached — Devin
22:35 — DECIDED — Models (replaces the 20:00 entry): `gpt-6.1-terra` reads the photos, audits every answer, settles disagreements, writes the flags and turns voice input into field changes; `gpt-6-luna` reads the conversation and notes and identifies speakers; reasoning effort `none`; `gpt-4o-mini-transcribe` for speech — measured with `scripts/bench.sh` on our 3 test visits (90 checks): this mix 86–87/90, about 17 s and $0.11 per visit at list price without caching; everything on `gpt-6-luna` 88/90 at $0.02; `gpt-5.4` 69/71 at about $0.57 and 24 s; `gpt-5.6-terra` 66/71, `gpt-6.2-sol` 67/71, `gpt-5.6-sol` 66/71 at 29–41 s and up to $1.30 per visit. Differences of 1–3 checks are within run-to-run noise, so the larger models bought nothing here; the mid-size model stays on photos and audit as a second, different pair of eyes — Harisankar / Devin
22:35 — DECIDED — Spend guard in dollars: `DAILY_USD_CAP` (default 10) stops model calls at that day's spend at list prices; `DAILY_TOKEN_CAP` stays as a second guard — a token cap says little once models differ 50× in price — Devin
22:35 — DECIDED — Test visits are now three (`tests/visits/`: becker, hoffmann, garage) and also check for false alarms (no asbestos flag where there is no corrugated roof) — one visit could not tell the models apart — Devin
20:50 — DECIDED — The page is four scenes walked in order (capture, fill, review, hand over); review starts with a queue of decisions one at a time, then the checklist one section at a time with the evidence beside the selected answer; design brief and review checklist in `docs/UI_BRIEF.md` — the first page was one long cluttered list — Harisankar / Devin
20:00 — DECIDED — Models: `gpt-5.4` reads photos, reads the conversation, audits answers and writes flags; `gpt-5.4-mini` only identifies speakers and routes voice input — measured on our Becker test visit: mini-only 39/46 with invented answers and a false asbestos flag (it calls Frankfurt pan tiles "corrugated"); gpt-5.4 46/46 in 29 s, about 185k tokens per visit — Devin
20:00 — DECIDED — Added an audit step: a second model call checks every proposed answer against its cited evidence; unsupported answers are dropped with the reason, weak ones go to a person — it removed the wrong "competing offer: yes" (the customer only said "I'm getting more offers") — Devin
20:00 — DECIDED — A photo's reading forces a conflict only when the photo is confident (0.75+); a measurement or document on site beats a photo — Devin
19:20 — DECIDED — Development and test runs use the small model (`gpt-5-mini` for both MODEL and MODEL_FAST by default) — about 75 in credits; a larger model only if the test visits show the small one failing — Harisankar
19:20 — DECIDED — What the consultant says by voice changes fields directly (one small call) and is recorded as "Corrected by voice"; anything else is kept as a voice note and read by the normal steps — a correction must feel instant — Devin
19:20 — DECIDED — A photo that disagrees with a statement on a choice field is always shown as a conflict, even if the model would resolve it — the brief's own example does this, and "a photo can also be misleading" — Devin
19:00 — DECIDED — Scope is the four minimum goals plus every stretch goal that fits: photo quality, voice notes, extra text sources, ask the homeowner, any checklist — "make it all encompassing, a really good backend that takes in all edge cases, usable on phone" — Harisankar
19:00 — DECIDED — Voice: notes and corrections are core; the copilot speaking the gaps is built as an on-demand "what's still missing?" step; realtime conversation is decided Sat 12:15 — the first two are the product, the third prevents second visits, the fourth is fragile on venue Wi-Fi — Harisankar / Devin
19:00 — DECIDED — Code lives in a new private repo `Hari0m-git/site-visit-copilot`; the starter kit stays as remote `kit` — keeps event code out of the generic kit — Harisankar
19:00 — DECIDED — Keep the kit stack (FastAPI + one plain HTML/JS page), one responsive app, local demo — fastest route to a demo that runs — Harisankar
19:00 — DECIDED — OpenAI is the provider (own key): vision, speech-to-text, text-to-speech — sponsor's models, one key — Harisankar
19:00 — ASSUMPTION — Pre-built boilerplate is allowed; not yet confirmed by the organisers — Harisankar asks (task D1)
19:00 — ASSUMPTION — Teammates code in parallel on the same repo; names and split not yet given — Harisankar
18:30 — DECIDED — The app is voice-first: voice is an option wherever the user gives input — Reonic slide 5: "make it as easy to use as possible. → Be voice-based." — Harisankar
18:30 — DECIDED — CONTEXT.md §10 is the source of truth for deliverables (working demo + recording, code + README, pitch deck); deadline Sat 12 Dec 23:59 — slides and CONTEXT.md disagreed — Harisankar
18:30 — ASSUMPTION — Photos arrive with no labels or meaningful file names; the pipeline must classify every photo itself — the 48 provided files are named `Gemini_Generated_Image_<id>` — Harisankar
