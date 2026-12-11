# PLAN v4: "It knows the difference between a guess and a fact, and it won't let you leave with a gap."

## v4 changes (after building answer keys for Reonic's 3 transcripts)

Agents read all 3 transcripts end to end and wrote answer keys: `data/lab/answer_keys/transcript-{1,2,3}.md`. A human still needs to review the low-confidence labels. The answer keys showed:

- **117 traps** (T1: 33, T2: 40, T3: 44), and **zero unresolved conflicts inside any transcript**. Every contradiction gets settled later in the conversation by a correction or a measurement. So the real difficulty is not "spot the conflict". It is:
  1. **Guess vs. fact.** "Beaver tails, I think" → corrected to Frankfurt pan. "About eighty" → measured 71 cm. "Six metres at least" → measured 3.60 m. "Ten, twelve metres" → measured 7.40 m. "As soon as possible" → "two, three months". Pitch "25°" → drone says 28°. Insulation "18 or 16" is never resolved.
  2. **Not this house / not this person.** A reference video plays with a 4th speaker about *another* customer's terraced house (T2). The homeowner's rented 4-unit house, his company's PV systems, his brother's offer for another house (T1). The neighbour's heat pump, shaft and offer (T3). The son's balcony kit (T2), which *does* count.
  3. **Suggestion vs. existing.** The consultant *suggests* a balcony power plant (T3), the wife *wishes* for a solar railing (T2), solar thermal is a *wish* (T1). None of these exist.
  4. **Numbers that look alike.** Meter number vs. meter reading vs. annual use. "3,500" used as litres/year and as litres left in the tank, with "3,600" meaning euros/year (T2). Heat pump kW vs. PV kWp. A 7 m pipe run vs. a 14 m neighbour distance (T1).
  5. **The consultant's own math slip (T3 seg 240–244).** "Forty-three thousand… subsidy about twelve thousand… about thirty thousand five hundred" is 31,000, and the homeowner then anchors his budget on 30,500. Code catches it; a model reading the transcript usually won't.
  6. **Photo-only truths.** Closed main-fuse covers in T1 and T2. "Free space for another meter" is the homeowner's word. Conflicts only appear when the photos are checked.

**New thesis:** most copilots extract the *final value*. Ours tracks **how each fact is known**: measured > corrected > stated > guessed > hearsay > suggested > about another house. It also records **when the answer changed and why**, so a guess never silently becomes a fact. This is general AI rigour the overall jury understands in 10 seconds, it is graded on Reonic's own data, and the answer keys show it is the core skill this data tests.


**Model choice (measured, Fri night; v3 on Reonic's 3 transcripts, costs from Langfuse):**

| Model | Accuracy | Invented | Cost / visit (transcript) | Time |
|---|---|---|---|---|
| gpt-5.4-mini | 63 % | 8 | $0.06 | ~15 s |
| gpt-5.5 | 94 % | 5 | $0.81 | ~80 s |
| **gpt-6.2-sol** | **96.6 %** | **2** | **$0.28** | **~60 s** |
| gpt-6.2-astra | 97.4 % | 2 | $1.02 | ~64 s |

Decision: **sol for reading (transcript sections, photo facts), mini only for photo sorting** ($0.003/photo, 48 photos in 19 s). Astra's +0.8 pt is one disputed label (two tile types) at 3.6× the cost. Giant prompt on sol: $0.11 per visit, 97.4 %, but no history and no quote checks.

**What v4 adds to v3:**
- **S4 claims get a `kind`**: measured | corrected | stated | guess | hearsay | suggestion | wish | other_property | other_person | small_talk. They also get `about_this_house` and the segment time. **S6 reconcile ranks by kind, then by time**, all in Python, and keeps the **full belief history per field**.
- **The belief timeline replay (new demo moment 1, on Reonic's own transcript):** scrub through the visit and watch fields fill and *change their mind with a reason chip*: "beaver tail (homeowner, guess, 11:40) → Frankfurt pan (consultant, correction, 11:52)". Talk about other houses greys out with "not this house". No staged data: it runs on the judges' own example.
- **Numbers check:** numeric claims with their operands are extracted by the model, recomputed in Python, and mismatches flagged ("30,500 stated, 31,000 computed"). This shows "models read, code counts" on stage.
- **Teach once, fix everywhere (P3 wow):** a planner corrects a field and says why. The lesson is stored per item, that item is re-run across every lab visit, and the screen shows "fixed 2 other visits, 0 regressions" live. That is learning from corrections, measured by the lab, and also Langfuse's "failures become datasets".
- **Exam graded** now has a real size: 117 traps from Reonic's own transcripts, scored caught/missed.

---

(v3 below still holds unless v4 overrides it.)

# PLAN v3: "It won't let you leave the house with a gap, and it never invents an answer."

Status: DECIDED by a supervisor/drafter/critic round (Fri 11 Dec evening): 4 strategist agents (Reonic jury, overall jury, technical depth + evals, feasibility) each drafted a plan, a critic attacked all four, the supervisor ruled. Team confirms → `/log decision`.
Inputs: `docs/BRIEF.md`, `brief/CONTEXT.md`. Hard deadline Sat 12 Dec 23:59. Pace is ours; checkpoints below are cut lines, not deadlines.

Overall-jury line (first 60 seconds): **"An AI that knows what it doesn't know, and asks for the one missing piece before it's too late."**

---

## 1. How the decision was made

| Direction | Reonic jury | Overall jury | Tech + evals | Feasibility | Verdict |
|---|---|---|---|---|---|
| A · Active copilot ("don't leave with a gap") | 8 | 8 | 6 | 7 | **Core story**, trimmed |
| B · Agent crew (roofer, electrician…) | 4 | 3 | 4 | 4 | **Cut**: reads as agent theatre; adds latency and run-to-run variance. Only its useful idea survives: a targeted verifier on conflicts, kept only if it measurably helps |
| C · House digital twin | 6 | 5 | 5 | 3 | **Architecture only**: the facts table *is* the house model; one pitch sentence, no "ask the house" chat |
| D · Several drafts per field | 5 | 2 | 7 | 5 | **Only on contested single-choice fields** |
| E · Generated test visits (50 cases) | 7 | 6 | 8 | 9 | **Core proof**, anchored on Reonic's own transcripts |

All four agreed on the floor: a generic checklist engine, separate steps, Python reconcile, evidence on every answer, edit → update, a "before you leave" list, a test lab in Langfuse with "invented answers" as the headline. No realtime voice, no coverage radar, no crew graph.

Critic's rulings (adopted):
- **Voice: keep, in its cheap form.** Push-to-talk voice note in, one spoken sentence out. Reonic's deck says "Be voice-based."
- **On stage, the presenter uses printed props, not a judge's phone.** The judge-QR flow is too exposed to Wi-Fi and unknown phones. QR is only for a table demo if it passes 3/3.
- **No € numbers unless a Reonic person gives them.** We measure our own business number (stopwatch, §3).
- **The blind spot all four drafts shared:** the converged plan is a very good version of what strong teams will build. What makes it ours is the three novel proofs in §3.

---

## 2. The product

1. **Planner view (desktop):** the Reonic checklist rendered from any checklist JSON. Each item shows value, status (Filled / Missing / Conflict / Needs human), confidence and evidence; one click opens the photo or the transcript quote. Edit = locked human answer, and only affected items re-run. Signatures always empty. Export = Reonic-format JSON keyed by id.
2. **Consultant phone screen:** push-to-talk voice note (gpt-4o-transcribe), photo button, and the **"Before you leave" gate**: open items ranked in Python by required × how many fields one capture resolves × severity. The top item is spoken (gpt-4o-mini-tts). Header: **"Safe to leave" / "Not yet: 2 things"**.
3. **Visit Lab page:** experiments, scores, "your exam, graded", the duel. Backed by Langfuse.

Asking the homeowner for what's missing (Reonic stretch goal) = a drafted message behind an approve button (`needs_approval=True`). It isn't on the stage path.

---

## 3. What only we will have (the three proofs)

1. **"Your exam, graded."** Reonic wrote the traps in its 3 transcripts. We hand-label ~25 key items per transcript (from the BRIEF trap list), run the pipeline, and show every planted trap as caught or missed, with the evidence quote and the one we still miss shown honestly. The judges can check it against their own answer key. This is the headline proof; synthetic tests are only for coverage and stress (they're circular otherwise).
2. **The giant-prompt duel, measured.** The same visits go through one giant prompt (same model, everything at once) and through our pipeline. We compare invented answers, trap recall and cost per visit, and on stage show **one concrete exhibit**: e.g. the giant prompt confidently invents a main fuse rating, or fills from the rented oil-heated house the homeowner mentioned. This turns Reonic's own judging sentence ("a real pipeline, not one giant prompt") into evidence. Run it first: if the gap is small, show it only as the Langfuse chart.
3. **Human vs copilot stopwatch.** Our pitch person fills the checklist from transcript 1 by hand, timed, then we count the traps they missed. "38 min, missed 3 traps vs 50 s, missed 0" (real numbers TBD). Caveat in the pitch: not a professional consultant.

Stretch: **evidence you can hear**. For voice notes, clicking an answer plays the 4-second clip where it was said (from the transcription timestamps).

---

## 4. Pipeline (technical depth)

| Step | What | Model | Notes |
|---|---|---|---|
| S1 sort + quality | photo → category, slot candidates (enum of real slot ids), quality issues | gpt-5.4-mini vision + Pillow blur/brightness in Python | 1 call per photo |
| S2 photo facts | photo → `{item_id, value \| not_visible, what_i_see}` for the items of its block only | gpt-6.2-sol vision | mini got a beaver-tail roof "unclear" in our test, sol got it right |
| S3 roles + scope | speakers → consultant / homeowner / other; segment ranges about **other properties** | gpt-6.2-sol, 1 call | T1 rented house, T2 "other buildings" |
| S4 transcript claims | per checklist block, over the **full** transcript (so a correction doesn't cross a chunk boundary) → `{item_id, part_id, segment_ids, verbatim quote, role, kind: stated/guess/corrected, about_this_house}` | gpt-6.2-sol, structured output with enums of real ids, blocks in parallel | |
| S5 grounding gate | quote must fuzzy-match the cited segment, ids must exist → else drop + log "ungrounded" | **Python** | cheap, the anti-invention guarantee |
| S6 reconcile | trust order (photo > consultant > homeowner), later beats earlier, out-of-scope dropped, disagreement → Conflict with both sides, nothing → Missing, required slot empty → Missing photo, conditions, human edits locked | **Python** | |
| S7 verifier | only on Conflict and single-source single-choice fields: "real conflict or two true answers?" Can only downgrade to Needs human, never invent | gpt-6.2-sol, ~5 calls | **kept only if the lab shows a gain** |
| S8 flags + gate | domain rules file (CONTEXT §8) in Python + 1 "what would an expert notice?" pass; gate ranking in Python | | |

- ~35 calls per visit, parallel, ~45–60 s cold. Incremental: new photo → S1+S2 for it + S6–S8; edit → S6–S8 only (<1 s); new voice note → S4 on the new segments.
- Hash cache per step, so a lab rerun only pays for the changed step.
- Langfuse trace per visit: `visit-run` → `photo:<id>` / `transcript:<block>` → generations; `reconcile`, `flags`, `gate` spans. Session = visit id. Named generations.
- **Measure now:** latency of one new photo through S1+S2 with sol (the critic expects 10–20 s, not <10).

---

## 5. Evals and Langfuse

Ground truth, three tiers, reported separately:
1. 48 photos labelled (the model proposes, a human corrects, ~40 min) → slot accuracy, tile type, quality flags.
2. **3 Reonic transcripts, ~25 key items each, hand-labelled** (~1.5 h). This is the headline set.
3. Synthetic: ~8 scenario cards → LLM-written transcripts + photos from the labelled pool (gpt-image-2 only for the asbestos roof, closed fuse box and no-tank boiler) → mutations (drop/blur a photo, flip a statement, add other-property talk, swap speakers, split roof types), capped at ~20, then 50 if time allows.

Metrics (Python → Langfuse scores): **invented rate** (headline), field accuracy, trap recall, grounding rate, cost and latency per visit; an LLM-as-judge "is the answer supported by its evidence?" on a sample.

**The one chart (Langfuse experiments):** v1 giant prompt → v2 pipeline → v3 roles + scope → v4 grounding gate → v5 verifier. Invented rate falls, trap recall rises, cost per step shown. Keep every bad run. Every human correction is added to the dataset ("failures become datasets").

**Langfuse 1-min video:** chart → the worst trace (v1 trusted the homeowner's "beaver tails") → the fixed step → the improvement → cost per visit.

---

## 6. The demo (5 min; prepare a 2-min cut for the overall round)

0. **(v4) Guess vs. fact on Reonic's own transcript (~1:00).** Replay transcript 1 with the timeline scrubber: fields fill and change their mind with reason chips; "not this house" greys out; the 30,500 vs 31,000 math slip from transcript 3 is flagged. *Then* moments 1–3, compressed, with moment 1 cut to the voice note + 2 photos.
1. **The voice visit (~1:30).** The presenter records a 30-s voice note + 2 photos; the rest of the visit is preloaded and pre-run. The checklist fills; asbestos roof and old meter cabinet are flagged; the homeowner-vs-photo conflict is shown side by side; one click opens the quote or photo.
2. **The gate (~1:30).** The phone speaks: "Before you leave: the main fuse is behind a closed cover." The presenter photographs the **closed-cover poster** → "Still closed, can't read the rating" (proof it really looks) → flips the poster → green → **"Safe to leave. Second visit: No."**
3. **The proof (~1:30).** "Your exam, graded" on Reonic's 3 transcripts → the duel (invented answers: giant prompt X vs ours ~0, plus the one exhibit) → the Langfuse chart → the stopwatch number.
4. **Close (~0:30).** "It won't let you leave the house with a gap, and it never invents an answer."

The required demo video must contain moment 2 (judges may watch the video first).

---

## 7. Build order and cut lines

- **P0, the floor (Reonic's minimum):** checklist loader + Reonic-format export → S1, S2 → S3, S4 + S5 grounding gate → S6 reconcile + S8 flags → API → planner view with evidence, edit, add photo → deployed. Run the **v1 giant-prompt baseline** on day one and keep it as the "before".
  - Cut line: if one visit doesn't fill end to end on the deployed URL by the night checkpoint, Saturday is P0 only.
- **P1, the proof:** hand labels (T1–T3 key items, 48 photos) → scorer → Langfuse dataset + experiments → duel → stopwatch run → synthetic visits (~20).
- **P2, the gate:** phone screen (push-to-talk, photo, gate list, TTS of the top item) → posters printed (matte) and tested under bright light, 3/3.
  - Cut line: if the gate isn't 3/3 by late afternoon Saturday, run it as a laptop upload without TTS.
- **P3, only if everything is green:** audio evidence clips → corrections into the dataset → second checklist swap ("any checklist, zero code change") → S7 verifier if the lab says it helps.
- **Ship:** feature freeze → 5-min video + 1-min Langfuse video → README (setup, pipeline, test results, known limitations, image sources) → new public repo without `data/` and `brief/` → `/ship-check` → submit well before 23:59.

Who: the user + coding agent own the backend, pipeline and lab. The frontend person builds the planner view, phone screen and lab page against the API (§8). The pitch person does the stopwatch run, the posters, asking Reonic, the deck, and the videos.

---

## 8. API contract (frontend can start now against these)

`POST /api/visits` · `POST /api/visits/{id}/photos` (multipart) · `POST /api/visits/{id}/transcript` (Reonic JSON) · `POST /api/visits/{id}/voice` (audio) · `POST /api/visits/{id}/run` · `GET /api/visits/{id}/checklist` (tree + per-item `{value, status, confidence, evidence[], note, locked}`) · `PATCH /api/visits/{id}/items/{item_id}` · `GET /api/visits/{id}/gate` (ranked open items + `safe_to_leave`) · `GET /api/visits/{id}/flags` · `GET /api/lab/results` · `GET /api/visits/{id}/export` (Reonic JSON).

---

## 9. Not building

Realtime voice API · coverage radar · agent-crew graph · digital-twin Q&A / planner chat · € pre-mortem without Reonic prices · homeowner QR on stage · native app · login · fine-tuning · 3D / measurements from photos.

---

## 10. Ask on site

1. **CSEE:** criteria for the overall prize, its format (table demo? video first? length?), and the submission channel.
2. **Reonic:**
   - prices for a meter cabinet replacement, an asbestos surprise and a second visit;
   - how many minutes a checklist takes by hand;
   - the second-visit rate;
   - what to do with two tile types on one roof.
3. **Langfuse:** deadline and channel for the 1-minute video.

## 11. Confidence (critic)

- **Reonic track: 7/10.** Biggest risk: a confidently wrong answer or a slow photo during the gate. Mitigation: "Needs human" on low confidence, and rehearsed latency.
- **Overall: 4/10.** Biggest risk: the cross-track jury sees "a good solar form-filler". Mitigation: the gate moment and the overall line in the first 60 s, and the exam + duel framed as general AI rigour ("knows what it doesn't know, proves it never invents").

## 12. Setup state (verified)

- **OpenAI:** the key works. Defaults are `gpt-6.2-sol` and `gpt-5.4-mini`. Also available: `gpt-4o-transcribe`, `gpt-4o-mini-tts`, `gpt-image-2`, `gpt-realtime`.
- **Langfuse:** auth OK, and a nested test trace arrived with its session and cost. Read data via `GET /api/public/v2/observations`; the v3 traces endpoint was removed on 16 Nov 2026. The skill is in `.claude/skills/langfuse`.
- **Data:** in `data/` (git-ignored). Work happens in the private `hackkit` repo; a separate public repo is made at submission.
