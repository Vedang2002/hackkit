# Klar: the site visit copilot

**Photos and the conversation from a home visit go in. The installer's checklist comes out, every answer with its
proof, and anything missing or contradictory flagged before the consultant leaves the house.**

A solar / heat-pump consultant spends an hour at a house, talks with the owners and takes photos. Afterwards someone
turns that into the installer's checklist. Anything missed (a closed fuse cover, an old meter cabinet, a fibre-cement
shed roof) means a second visit or a surprise on installation day.

Built for the Reonic track of the CSEE × OpenAI Hackathon, Munich, December 2026.

## What it does

- **Fills Reonic's checklist** (any checklist in Reonic's block format; nothing about one checklist is in the code)
  from a transcript in Reonic's JSON, voice notes, typed notes or a pasted homeowner email, plus unsorted photos.
- **Every answer has its proof:** the quote with its time, or the photo. Status per field: filled, missing,
  conflict (sources disagree) or needs a person. Signatures stay empty.
- **Photos sort themselves** into the checklist's upload slots; blurry, dark or glary photos are named so they can
  be retaken on site.
- **Flags an installer would raise:** possible asbestos, an old meter cabinet, a main fuse behind a closed cover,
  a photo that contradicts what was said.
- **On the phone, during the visit:** capture photos and voice notes, see what is still missing, correct a field by
  voice ("no, it's the heat pump tariff"), undo.
- **Hand over:** export in the brief's JSON shape, and a drafted message asking the homeowner for what is still open.

## Run it

```
python -m venv .venv && .venv\Scripts\activate      # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env                                # put OPENAI_API_KEY in it (Langfuse keys optional)
python -m uvicorn app.main:app
```

Open http://localhost:8000 (the story of a visit) or http://localhost:8000/app (the app). Phone layout:
http://localhost:8000/static/phone.html. Offline tests (no key needed): `python scripts/smoke.py` and
`python scripts/test_pipeline.py`.

Reonic's example data is not in this repo (organiser data). Put their transcripts in `data/transcripts/` and their
photos wherever you like; upload them in the app.

**Spend:** model calls stop once the last 60 minutes cost `HOURLY_USD_CAP` (default $10, across the server and the
test scripts) or the day costs `DAILY_USD_CAP`. Costs are computed from OpenAI's list prices in `app/config.py`.

## How it works

Separate steps, not one prompt. Models read and judge; Python checks quotes, counts, ranks and decides statuses.
Photos and conversation run in parallel. A new photo or note re-runs only what it changes.

| Step | Who | What |
|---|---|---|
| Read each photo | vision model (`MODEL_VISION`) + Pillow | what it shows, readable text ("3 x 35 A"), what is hidden, risks, quality issues; sharpness and brightness are measured in code |
| Sort photos | code | slot per photo from the reader's proposals; duplicates found by image hash |
| Who is speaking | fast model | consultant / homeowner / a played video |
| Read the conversation | `MODEL_READ`, one call per checklist section | answer, basis (measured, corrected, stated, estimated…), quotes, what it replaced |
| Verify | code + audit model | every quote must exist in the cited line; a sceptical second model drops answers the evidence does not support |
| Cross-check | code + judge model | photo vs. conversation: agreement raises confidence, a contradiction becomes a **conflict** with both sides, never silently settled |
| Photo quality | code | the checklist's own quality items, ticked or not from each photo's issues |
| Flags | judge model, then code | risks for the planner, grounded in this visit; retake list for unusable or glary photos |

Every step is logged to the visit's trace (shown in the app) and to **Langfuse**: one trace per visit run, a span per
step, each model call nested under its step with tokens, cost and latency (`app/llm.py`).

## How we know it works

There is no real data with known answers, so we made our own and score every field in code
(`lab/score.py`): correct, wrong, missed, **invented** (filled something the visit does not settle), overconfident.

- **20 generated complete visits** (`data/lab/synth/`): a model first invents a house and its true checklist, plants
  5 traps from a catalogue, then writes a 30-minute conversation and generates 8 photos from that truth.
  Visits 13–20 were made after the prompts were last tuned on 1–12.
- **Reonic's 3 transcripts** with answer keys we wrote line by line (55 fields each).

`python scripts/lab_run.py synth` / `reonic`. Results land in `data/lab/results/` and on the app's
"How we know it works" page.

| Test set | Fields right | Invented answers | Traps caught | Time · cost per visit |
|---|---|---|---|---|
| 20 generated visits (conversation + 8 photos each) | 96.4 % | 3 | 100/100 | 23 s · $0.06 |
| of which held out (8 visits, never tuned on) | 95.2 % | 1 | | |
| Reonic's 3 transcripts (no photos) | 94.0 % (94.9 % averaged over 3 runs) | 2 | | 20 s · $0.04 |

Planted traps, caught per kind: asbestos in an old roof 9/9, a photo too blurry or glary to read 7/7, a guess, measured later 7/7, main fuse behind a closed cover 8/8, the homeowner corrects themselves 9/9, a change of mind at the end 4/4, two numbers that look alike 9/9, something nobody mentioned 10/10, an outdated meter cabinet 10/10, talk about a different house 10/10, a photo that contradicts the talk 9/9, a suggestion, not a fact 8/8.
A photo trap counts as caught when the planner is told about it (a flag or a note naming it). Strict count, where the
field itself must match the key: old meter cabinet 5/10, everything else unchanged.
Measured 2026-12-12 02:43 with MODEL_VISION=gpt-6.1-terra, MODEL_READ=gpt-6.1-terra, MODEL_AUDIT=gpt-6.1-terra, MODEL_JUDGE=gpt-6.1-terra, MODEL_FAST=gpt-6-luna.

What changed the numbers tonight, measured on the same visits:
- **Reading model:** the fast model (`gpt-6-luna`) read the conversation at 91 % on Reonic's transcripts (two runs:
  93.1 %, 88.9 %); `gpt-6.1-terra` at ~95 % (94.9 %, 95.7 %) for about 2 cents more per transcript. `gpt-6.2-sol`
  was no better (95.7 %) at five times the price. Terra is now the default.
- **Photo resolution:** the reader now gets photos at 1536 px instead of 1024. At 1024 it could read the label
  "3 x 35 A" but not the "35A" on each fuse, so it would not confirm the main fuse; at 1536 it reads both, and the
  meter reading too. Generated visits: 96.2 % → 96.4 %, same cost per visit.
- **Retake flag:** a photo that is usable but glary or blurry is now named in the flags ("Retake before you leave"):
  the glare trap went from 2/7 to 7/7.
- **A rule we tried and removed:** "a choice for one system answers only that system's part" removed 3 invented
  § 14a answers, but left the field open in 13 visits whose key expects it in both parts. The generated keys
  disagree with each other here, so the rule was tuning to key noise. We kept it out.

Run-to-run noise is real: transcript 3 scored between 87 % and 92 % in four runs of the same version (39 scored
fields, so one field is 2.6 points). Quote averages over several runs, not a single best run.

## Known limitations

- **Old meter cabinet:** flagged in 10/10 visits, but the field "meter cabinet replacement" matches the key in only
  about half; the generated keys themselves disagree (Yes / Not sure / open for the same kind of cabinet).
- **Photo quality items** are the most frequent miss: when no photo landed in that part of the checklist, the item
  stays open rather than ticked.
- **Generated test data:** the visits and photos are model-made. They are hard (spoken IDs, corrections, other
  people's houses), but real visits will be messier. The answer keys for Reonic's transcripts were written with a
  model's help and reviewed by us.
- **Voice in the browser** needs https (or localhost).

## Repo

```
app/main.py        API + pages            app/pipeline.py   the steps above
app/llm.py         every model call       app/prompts/      one prompt per step; app/knowledge/domain.md
app/static/        the app (index.html, app.js, app.css), phone.html, landing/ (the story page)
checklists/        Reonic's example checklist and a wallbox checklist (any checklist works)
lab/, scripts/lab_run.py   scorer and test runner      tests/visits/   scenario visits (scripts/evaluate.py)
docs/              brief, decisions, pitch; docs/KIT.md = the hackathon kit this started from
```
