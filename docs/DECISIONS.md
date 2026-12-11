# Decisions (newest on top, append-only)

Format: `HH:MM — DECIDED / NOT DOING / ASSUMPTION — what — why — who`

Fri 23:45 — DECIDED — Teach once, fix everywhere: a planner correction with "teach" becomes a lesson that the conversation step reads on every visit; its impact is checked on all test visits (tile type: fixed 1, broke 0 of 13) — learning from corrections, measured — Claude
Fri 23:30 — DECIDED — Phone page at /phone (photo, voice note, ranked "Before you leave", spoken next step, green when safe). Frontend person may restyle; API stays — the video's key moment must work end to end — Claude
Fri 23:15 — DECIDED — LLM-as-judge for free-text content (model grades, Python counts). It found facts dropped from notes fields; prompt fix took free-text content 77% -> 89%, accuracy unchanged (Langfuse experiment v5) — this is the Langfuse "found a failure, fixed it, measured it" story — Claude
Fri 23:00 — DECIDED — A visit can carry its own checklist template (POST /api/visits/{id}/checklist). A German heat-pump checklist filled from the same visit with no code change — proves "nothing hardcoded", any language — Claude
Fri 22:30 — DECIDED — Generated complete test visits (scripts/synth.py): truth first, then talk + photos with 5 planted traps each, scored by Python. Reonic's photos and transcripts don't belong together — Claude
Fri 22:00 — DECIDED — Conversation step split into ~4-item parallel calls; fast model for speaker roles and "which photos are needed"; 120 s timeout + retry (one call once hung 600 s). Full visit 94 s -> 40 s, $0.46, accuracy unchanged — Claude
Fri 21:30 — DECIDED — Gate rules (Python): conflicts > hidden > missing required photo > retake > question; a question goes before the photo it decides; only the newest photo of a slot counts; fix-on-site actions come from the photo step — Claude
Fri 21:30 — NOT DOING — Breaking grid-operator seals: a sealed main-fuse cover is not "fixable on site" (the model refuses on its own; we keep it) — Claude
Fri 20:45 — DECIDED — Hand-in is a 5-min demo video + code with README + short deck. Judging is video-first, so the gate moment only has to work on camera — user
Fri 20:00 — DECIDED — sol for reading (conversation, photo facts), mini for sorting and simple judgements: measured on 3 transcripts (sol 96.6% $0.28; gpt-5.5 94% $0.81; astra 97.4% $1.02; mini 63%) — Claude
Fri 19:00 — DECIDED — v3 (answer + typed history per section, Python verifies quotes) over v2 (typed claims): v2 lost to one giant prompt (87% / 10 invented vs 97.4% / 0); v3 matches it at 96.6% and adds evidence + history — measured, not assumed — Claude


