# Demo runbook: the "Before you leave" moment

Rehearsed on Fri night; every step below produced the shown result.

## Assets (all git-ignored, under `data/`)
- **Demo visit `0a2742ab`, "Hildesheim visit (demo)":** the generated visit synth-006 (30-min conversation + 7 photos
  of one house), plus 6 extra photos of the same house in `data/demo/house/` and `data/demo/fuse-closed.png`.
- **To add on camera:** `data/demo/fuse-open.png` (same kind of cabinet, cover removed, "3 x 35 A").
- **Spoken answer:** "They told me they don't have any other offer, we're the only company they asked."
- **Rehearsal copy:** `data/visits/rehearsal` (already green). Never record on it.

## Before recording
1. `uvicorn app.main:app` (local), open http://localhost:8000/phone?visit=0a2742ab
   - Phone over Wi-Fi: `uvicorn app.main:app --host 0.0.0.0`, then http://<laptop-ip>:8000/phone?visit=0a2742ab.
     Taking photos works over http. Recording in the browser needs https; without it, the button falls back to the
     phone's recorder app.
2. Reset the demo visit if it was used:
   - delete `data/visits/0a2742ab/photos/fuse-open.png`;
   - remove the voice-note lines at the end of `data/visits/0a2742ab/transcript.json`, or re-upload
     `data/lab/synth/synth-006/transcript.json` via `POST /api/visits/0a2742ab/transcript`;
   - touch `fuse-closed.png` so it is the newest photo;
   - press "Check again".
3. The screen should show **2 things to settle**:
   - "Have a qualified electrician photograph behind the lower cover if it is unsealed."
   - "Ask: Competing offer received?"

## On camera (~60 s)
1. Read the top item aloud, or press "Read aloud" (TTS).
2. "Take photo" and pick `fuse-open.png` (or photograph the printed poster of it). After ~15 s, the fuse item is gone.
3. "Voice note" and say the competing-offer answer. After ~50 s (the whole conversation is re-read), the screen turns green:
   **"Safe to leave. Nothing blocking. No second visit needed."**
   - Cut the wait in the edit, or show the planner view meanwhile.

## Other proof shots
- **Checklist:** `GET /api/visits/0a2742ab/checklist` or the frontend's planner view (`?api=http://localhost:8000&visit=0a2742ab`).
  Look for: the asbestos flag on the shed roof, the tile type corrected by the consultant, the look-alike meter numbers.
- **German checklist:** visit `demo-1-de-checklist` (same visit, different installer's template, zero code change).
- **Teach once:** `POST /api/lessons/<tile type id>/check` gives fixed 1 / broke 0 across 13 visits (takes ~90 s).
- **Langfuse:** experiments v1 to v5 on dataset `reonic-transcripts`. The v5 run is the "judge found dropped facts,
  fixed, 77 → 89 %" story.
