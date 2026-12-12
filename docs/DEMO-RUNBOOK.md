# Demo runbook (merged app)

Rehearsed on Sat 12 Dec, ~03:30. Every result below was seen in the app.

## Start
```
.venv\Scripts\python -m uvicorn app.main:app
```
- http://localhost:8000: the landing page (a visit drawn as a blueprint; scroll). "Open the app" goes to `/app`.
- http://localhost:8000/app: the app. Phone layout: http://localhost:8000/static/phone.html.
- Phone over Wi-Fi: `--host 0.0.0.0`, then `http://<laptop-ip>:8000/app`. The microphone needs https or localhost.

## Visits already in the app (all git-ignored, in `var/`)
| Visit | Use |
|---|---|
| **Hildesheim visit (demo)** | record on this one. Generated visit synth-006: 30-minute conversation + 14 photos of one house, including a closed fuse cover |
| Hildesheim visit (rehearsal) | the same, already used once: the open fuse box photo was added |
| Hildesheim visit (first try, 1024 px photos) | older copy, ignore |

Demo assets: `data/demo/fuse-open.png` (the open fuse box, "3 x 35 A"), `data/demo/house/*.png`,
`data/lab/synth/synth-006/` (conversation and photos).

## The 5-minute story (what the app shows at each step)
1. **Capture.** Open the demo visit → Capture: photos sorted into the checklist's slots, "1 photo still to take".
2. **Fill.** "The checklist filled itself in ~35 seconds", with each step and its time: reading photos, who is
   speaking, reading the conversation, checking every answer against its evidence, cross-checking photos and
   conversation, risks.
3. **Review.** "Needs you": the few decisions left for a person, each with the quote or the photo it came from.
   Correct one by voice or a tap; it is kept through re-runs.
4. **Hand over.** Flags for the planner: possible asbestos on the outbuilding roof, main fuse not visible, no free
   meter position, doorway 74 × 188 cm. Export the JSON; draft the message to the homeowner for what is still open.
5. **How we know it works** (top right): 100/100 planted traps caught on 20 test visits, field accuracy, held-out
   score, Reonic's transcripts, cost and time per visit.
6. **Langfuse:** one trace per visit run, each step a span, every model call with tokens and cost.

## The fuse moment: what really happens
Add `data/demo/fuse-open.png` to the visit (Capture → camera, or drag the file in).
- Before: "The main fuse rating is not visible."
- After (~17 s): the copilot reads "35 A" on the fuses and the label, and the flag becomes "verify whether the exposed
  35 A links are the main fuses". It does not clear on its own, and that is right: in German houses the main fuse
  usually sits in the house connection box, not in the meter cabinet. Say this on camera: it narrows the question
  instead of guessing.
- To close it, the consultant answers by voice or types it; that is a human answer and is never overwritten.

## If something goes wrong
- "The last hour's spend reached …": the spend cap (`HOURLY_USD_CAP`, `DAILY_USD_CAP` in `.env`). Raise it, restart.
- A run takes longer than a minute: a model call can hang; it times out after 120 s and retries.
- Never record on the rehearsal copy; make a new one by running
  `scripts/lab_run.py synth-006` (scored copy) or re-uploading the files into a new visit.
