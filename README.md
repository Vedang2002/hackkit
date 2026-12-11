# Site Visit Copilot

**It knows the difference between a guess and a fact, and it won't let you leave with a gap.**

A solar / heat-pump consultant spends an hour at a house, talks with the owners and takes photos. Afterwards
someone has to turn that into the installer's checklist. Anything missed, like a closed fuse cover, an old meter
cabinet or a fibre-cement shed roof, means a second visit or a surprise on installation day.

The copilot takes the conversation (Reonic transcript JSON or a voice note) and the unsorted photos, and returns:

- **The filled checklist in Reonic's own format.** Each answer comes with its evidence (quote and timestamp, or
  photo), a status (filled, missing, conflict or needs a human) and a confidence. Signatures stay empty.
- **How each answer changed during the visit:** "beaver tails, I think" (homeowner, guess) → "these are Frankfurt
  pans" (consultant, corrected).
- **Flags an installer would raise:** possible asbestos, an old meter cabinet, photo vs. conversation conflicts,
  unreadable photos.
- **"Before you leave":** a ranked list of what to fix while still on site, read aloud. The top item might be
  "Remove the cover and photograph the main fuse". It clears when a new photo shows it.

Also included:
- **Teach once, fix everywhere.** A planner corrects a field and says why. The reason becomes a lesson the copilot
  reads on every later visit, and it is immediately re-checked on every test visit with a known answer. Example: "if
  the roof has two tile types, take the one where the PV goes": fixed 1, broke 0 of 13 visits.
- **Any checklist.** Upload a different Reonic-format template per visit. A German heat-pump checklist from
  "another installer" filled from the same visit with no code change (main fuse 35 A from the photo, roof =
  concrete tiles, timeline 3–6 months from a late change of mind).
- **Phone page** (`/phone`): take a photo or record a voice note, see and hear the next thing to settle, and
  watch it turn green: "Safe to leave. No second visit needed."

## How it works

The pipeline uses separate steps rather than one giant prompt. Models read and judge; Python counts, checks and
decides.

| Step | Who | What |
|---|---|---|
| S1 sort photos | strong model (low detail) + Pillow | which upload slot, quality issues (blur, glare, finger, cover closed); sharpness is measured in Python |
| S2 read photos | strong model | facts visible on the photo (tile type, "3 x 35 A"); what is hidden; what an installer would flag, and whether it can be fixed on site |
| S3 speakers | fast model | who is consultant / owner / other; which passages are about another house |
| S4 read the conversation | strong model, ~8 parallel calls | answer + typed history per item (measured, corrected, stated, wish, guess, hearsay, suggestion, other property) with quotes |
| S5 verify | **Python** | every quote must match its cited line (fuzzy ≥ 0.6) or it's dropped; a filled answer without grounded support → "needs human"; a "suggestion" or "other house" alone → missing |
| S6 merge photos + talk | **Python** | photo agrees → confidence up; photo fills a gap → filled; photo vs. firm statement → **conflict**; photo vs. guess → photo wins (noted) |
| S7 which photos are needed | fast model | no solar thermal → no solar-thermal photo needed |
| S8 gate | **Python** | ranks conflicts > hidden facts > missing required photos > retakes > questions; a question goes before the photo that depends on it; only the newest photo of a slot counts |

Nothing about this checklist is hardcoded. Items, options, photo slots and required flags are read from the
checklist JSON at runtime. Model calls go through `app/llm.py` only, are cached by input (so re-runs and corrections
are cheap), have a 120 s timeout with retries, and are traced in Langfuse.

## How we know it works

**Answer keys.** For Reonic's 3 transcripts we wrote answer keys for all 55 fields each (117 planted traps), and
the code scores every field: correct / wrong / missed / **invented** / overconfident.

| Version | Accuracy | Invented answers (3 visits) | Time per visit | Notes |
|---|---|---|---|---|
| v1: one giant prompt | 97.4 % | 0 | ~110 s | no evidence or history; baseline |
| v2: typed claims, Python ranks | 86–87 % | 10 | ~150 s | **lost**, so we dropped it |
| v3: answer + history per section, Python verifies | 96.6 % | 2 | ~60 s | evidence + history for every answer |
| v4: v3 split into small parallel calls | 96.6 % | 2 | ~35 s | |
| v6: v4 + two reading rules found by the scenario visits (below) | 97.4 % | 2 | same calls as v4 | current |

We measured instead of assuming. The giant prompt is a strong baseline on the conversation alone. Our version
matches it, adds checked evidence and history for every answer, and handles photos, conflicts and the gate, which
one prompt can't.

Model choice (same pipeline, Reonic's 3 transcripts): `gpt-6.2-sol` 96.6 % at $0.28 per visit; `gpt-5.5` 94 % at
$0.81; `gpt-6.2-astra` 97.4 % at $1.02; `gpt-5.4-mini` 63 % at $0.06. We use sol for reading and for sorting photos, and mini for speaker
roles and simple judgements. Photo sorting, measured on 96 generated photos with a known slot: sol 91 % right on
its first choice (98 % if any of its choices counts) at $0.007 per photo, mini 75 % (82 %) at $0.003. We switched. A full visit (30-minute conversation + 13 photos) costs about **$0.46** and takes **~40 s** without cache
(it was 94 s before we split the conversation step; measured from Langfuse traces). Adding one photo to a visit
re-runs only that photo: ~10–20 s.

**Generated complete visits.** Reonic's photos and transcripts don't belong together, so `scripts/synth.py` makes
complete visits with a known truth. A model first invents a house and its true checklist answers, and plants 5
traps from a catalogue: guess then measured, homeowner corrected, neighbour's house, consultant suggestion, look-alike
numbers, never discussed, photo contradicts talk, closed main fuse, old meter cabinet, asbestos roof, glare, late change.
Then it writes the conversation and generates the photos from that truth.
The full pipeline (conversation + 8 photos + gate) is scored against the truth, and each trap is checked to see
whether it was caught.

20 generated visits: **97.4 % of fields right**, 10 invented answers in total, **99/100 traps caught**.
8 of them were generated after the rules below were written, so nothing was tuned on them: synth-013 to 016
(each forced to contain the two traps those rules target) score 96.8 % with 19/20 traps, and synth-017 to 020
(random traps) score 97.4 % with 20/20.

| Trap | Caught | | Trap | Caught |
|---|---|---|---|---|
| asbestos roof | 9/9 | | lookalike number | 9/9 |
| glare unreadable | 7/7 | | never discussed | 10/10 |
| guess then measured | 7/7 | | old meter cabinet | 10/10 |
| hidden main fuse | 8/8 | | other property | 10/10 |
| homeowner corrected | 9/9 | | photo contradicts talk | 8/9 |
| late change | 4/4 | | suggestion not fact | 8/8 |

What the misses are (we read every one):
- **Held-out miss, synth-013:** the consultant says "same finish on the garden slope" after the homeowner's "flat
  tiles", and the reader counts that as the consultant confirming flat tiles, so the photo can't overrule it. We
  flag a conflict rather than pick a side. Left unfixed on purpose: tuning on it would spoil the held-out check.
- **Old meter cabinet:** the photo reader flags the wooden board and screw-in fuses in 10/10 visits; its answer to
  "replacement?" matches the key in 6/10. The generated truth itself disagrees on this item (Yes, Not sure and left open
  for the same kind of cabinet),
  so the trap counts as caught when the flag names it, like the other photo traps.
- **Invented answers (8 in the first 16 visits):** 3 are § 14a "Module 1", where the homeowner clearly picks it but the generated key
  says open (a key error), and 1 is the cabinet "Yes" above where the key says open. The real ones: quality-check boxes ticked from a different photo (3), a summary written into "anything else noticeable" (1).

One rule came straight out of this test set. At first "photo contradicts talk" was caught 0/4: we flagged a conflict
each time, but the photo was right (the homeowner said "flat tiles", and the spare tile in the photo is stamped
"Frankfurter Pfanne"). Now a photo outranks a homeowner's claim (not a consultant's measurement), and when photos
disagree, the one taken for the question's own upload slot wins over a shed in the background: 4/4.

**Four scenario visits.** The generated visits all have the same shape. These four (`tests/visits/*.zip`, also
generated: a model wrote each conversation, an image model made the photos) each cover one unusual situation, with
the expected answers written down before the pipeline ran: `python scripts/own_visits.py`.

| Visit | What it tests | Checks passed |
|---|---|---|
| Aydin | the photos know better than the homeowner | 39/40 |
| Novak | voice notes and an email, no conversation | 31/31 |
| Petersen | existing PV, two meters, and talk that is not about this house | 40/42 |
| Schmitz | flag it, don't invent it | 33/36 |

**143/149 checks pass**: fields 92/93, photo in the right slot 34/37, bad photo
recognised 4/5, warnings raised 6/6, no false warnings 2/2, other-house talk kept out 5/6.
The Novak visit has no conversation; its voice notes and the owner's email go in as extra transcript lines (the app
has no separate email upload).

The first run passed 138/149 and showed two reading mistakes, which became two general rules in the prompt:
- A meter's serial number was also written into "meter cabinet number" (the generated visits showed the same
  mistake). Rule: a number answers only the question about the object it was read from.
- A tenant's balcony module, mentioned in the owner's email, was treated as "another property" and the building
  got "no existing PV". Rule: equipment on this building counts, whoever in the building owns it.

Re-run on everything: scenario visits 138 → 143, Reonic's transcripts 96.6 → 97.4 %, generated visits 97.3 → 97.4 %
with the neighbour's-house trap still caught 10/10. These rules were written after seeing these four visits, so
their score is not a held-out number. Still open: three photos in the wrong slot, one dark photo not marked dark,
one answer handed to a person although it was right, and one note that names the other house while excluding it.

**Free-text content.** A model judges each free-text answer against the key (correct / partial / wrong), and
Python counts the verdicts. It found that notes fields dropped facts (building age, oil quantities). One prompt
change took free-text content from **77 % to 89 %**, with accuracy and invented answers unchanged.

**Langfuse.** Every run is traced (step tree, cost, latency). Versions v1–v5 are experiments on the dataset
`reonic-transcripts`, scored by the same Python scorer plus the free-text judge.

## Run it

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt   # Windows: .venv\Scripts\pip
cp .env.example .env        # OPENAI_API_KEY; optional LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY
# put a Reonic checklist JSON in data/checklist/examples/ (and transcripts / photos wherever you like)
uvicorn app.main:app --reload
```

| Endpoint | |
|---|---|
| `POST /api/visits` | create a visit |
| `POST /api/visits/{id}/photos` | upload photos (multipart, many at once) |
| `POST /api/visits/{id}/transcript` | Reonic transcript JSON |
| `POST /api/visits/{id}/voice` | a voice note (transcribed, appended) |
| `POST /api/visits/{id}/run` | run the pipeline |
| `GET /api/visits/{id}/checklist` | checklist tree with value, status, confidence, evidence, history |
| `PATCH /api/visits/{id}/items/{item_id}` | planner correction: locked, survives re-runs, re-runs the visit |
| `GET /api/visits/{id}/gate` (+ `/gate/say.mp3`) | "Before you leave" list and its spoken top item |
| `GET /api/visits/{id}/flags` | what an installer would flag |
| `GET /api/visits/{id}/export` | the filled checklist in Reonic's JSON format |
| `POST /api/visits/{id}/checklist` | use a different checklist template for this visit |
| `PATCH …/items/{item_id}` with `"teach": true` | keep the correction's reason as a lesson for every visit |
| `POST /api/lessons/{item_id}/check` | re-run that item on all test visits with and without the lesson |

Scripts:
- `scripts/visit.py <visit.json>` runs one visit from files.
- `scripts/gate_replay.py <id> <photo>…` adds photos one by one and shows the gate.
- `scripts/lab.py --variant v3` scores against the answer keys.
- `scripts/experiment.py run v1 v4` runs Langfuse experiments.
- `scripts/synth.py make 12 && scripts/synth.py score` generates and scores complete visits.
- `scripts/smoke.py` runs offline tests.

## Known limitations

- **The free-text judge is a model.** It can be lenient or strict; it never sees our pipeline's reasoning, only the key and the answer.
- **The answer keys were written with AI help and reviewed by us**, so a few labels are debatable, e.g. a roof with two tile types.
- **Voice notes aren't split by speaker.** Every voice-note line is labelled as the consultant.
- **Photo traps (asbestos, hidden fuse, glare, old cabinet) count as caught when a flag or gate item names them.** That is a keyword check, not a human review.
- **The photo-over-homeowner rule was found on 12 generated visits;** the 4 held-out visits check it (3/4). Four visits is a small held-out set.
- **The scorer counts a key's "Not applicable: ..." the same as an answer left open,** because it already counted ours that way.
- **The photo test set is generated**, apart from Reonic's 48 example photos. We have not tested on real photos from a real visit.
- **"Fixable on site" is the model's judgement.** It can be too eager (asking for extra measurements) or too shy. A sealed grid-operator cover is deliberately not "fixable".
- **Business numbers** (minutes per checklist by hand, second-visit rate, cost of a missed cabinet) are still to come from Reonic.

The challenge data (Reonic's checklist, transcripts and photos) is not in this repo: it was provided for the
hackathon only.
