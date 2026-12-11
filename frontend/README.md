# Frontend sandbox (separate from the app)

A design playground for the three screens in `docs/PLAN.md`: planner view with the
belief replay, the consultant's "Before you leave" phone screen, and the test results.

It is **not wired to the backend**. Nothing in `app/` imports or serves this folder,
and this folder never calls `app/`. Render does not deploy it. When the API in
PLAN §8 exists, we port the screens into `app/static/` in one step.

## Run it

From the **kit root** (so the page can read `data/`, which stays git-ignored):

```
python -m http.server 5500
```

Open http://localhost:5500/frontend/

Port 5500 does not clash with the FastAPI app (8000).

## Where the data comes from

| Screen | Source (read at runtime, never copied) |
|---|---|
| Checklist tree | `data/checklist/examples/checklist.example.en.json` |
| Values, status, evidence | `data/lab/answer_keys/transcript-1.json`, the human answer key, **not pipeline output**. The page says so in a banner. |
| Quotes and times | `data/transcripts/transcript-1.json` |
| How each answer changed over time | `frontend/mock/beliefs.js` (segment numbers only, hand-made from the T1 trap list) |
| Test results | `data/lab/results/*.json` (real runs) |

## Later: point it at the real API

`frontend/data.js` has one switch: open `/frontend/?api=http://localhost:8000&visit=<id>`.
That path follows the PLAN §8 contract but is untested until the endpoints exist.
