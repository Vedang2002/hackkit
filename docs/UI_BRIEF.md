# UI brief and review loop

Two prompts. The first says what the UI must be. The second is run after every change, against screenshots.

## 1 · Design prompt

Build the Site Visit Copilot as **four scenes the user walks through in order**, never as one long page:

| Step | Scene | The one thing it shows | The one action |
|---|---|---|---|
| 01 | **Capture** | The photos the checklist asks for, ticked off as they arrive; the conversation, notes and messages beside it | Fill the checklist |
| 02 | **Fill** | The copilot working: photos being read, steps ticking, then the result | Review what needs you |
| 03 | **Review** | First a queue of decisions, one at a time. Then the checklist, one section at a time | Decide / Next |
| 04 | **Hand over** | What the planner must know, what is still open | Download / ask the homeowner |

Rules:
- **One question per screen.** Each scene has one headline, one primary action, and nothing that belongs to another step.
- **Answers first, proof on demand.** A checklist row is question → answer → a quiet status mark. Evidence (photo, quote in its
  conversation, replaced statements) lives in a side panel for the selected row, never inline in the list.
- **Quiet when fine, loud when not.** A filled answer has no badge. Conflict is coral, "check this" is amber, missing is a
  hollow mark. Colour is spent only where a person must act.
- **Sequential by default.** Every scene has an obvious "next". Review has previous/next for decisions and sections, and
  works with the arrow keys.
- **Voice first.** One orb, always in the same place, is the copilot: hold it and talk. It is the only decorative element
  and the only thing that moves when nothing is happening.
- **One wow moment:** the Fill scene. Dark, full-bleed, photos light up as they are read. Everything else is calm.
- **Look:** editorial, not dashboard. Warm paper, near-black ink, one volt-lime accent that always means "the copilot".
  Large tight headlines, hairlines instead of boxes, small monospace labels in parentheses, numbered steps.
- **Words:** the consultant's and planner's, in plain sentences. No "run", "pipeline", "payload", "candidate".
- **Works** at 1280×720 (projector) and at 390 px wide (phone, one thumb). Every state has a URL.
- Plain HTML, CSS and JavaScript in `app/static/`, no build step, nothing loaded from the internet.

## 2 · Review prompt (run after every change)

Take screenshots of every scene at 1280×720 and 390×844 (`python scripts/shot.py name=url …`), look at each, and answer
honestly. Any "no" is the next thing to fix. Stop only when every answer is yes.

1. **Three-second test.** Looking at the screenshot cold: is it obvious which step this is, what it is telling me, and
   what I press next?
2. **One thing.** Is there exactly one headline and one primary action? Could anything be removed or moved to another
   step without loss?
3. **Hierarchy.** Squint: are there at most three levels of emphasis? Is the most important thing the largest or the
   only coloured thing?
4. **Clutter.** Count boxes, borders, badges and colours. Is each one doing a job? Is any text repeated?
5. **Sequence.** Is "next" visible without scrolling? Can I get through the whole visit with the same control each time?
6. **Trust.** For the selected answer, can I see in one glance where it came from, and change it in one action?
7. **Attention.** Do the conflict, the missing photo and the high-risk flag stand out from everything that is fine?
8. **Craft.** Alignment to a grid, consistent spacing, no clipped or overlapping text, no orphan words in headlines, no
   default-looking controls, images not stretched.
9. **Phone.** Same checks at 390 px: nothing cut off, targets at least 44 px, the orb reachable with a thumb.
10. **Would this be at home next to the reference sites** (osborne-systems.com, daikifujita.com) in confidence and
    restraint? If it looks like an admin panel, it is not done.

## 3 · Running the loop

```
.\kit dev                                   # the app on http://localhost:8000
python scripts/shot.py home=http://localhost:8000/app#/?still capture=http://localhost:8000/app#/v/<id>/capture?still ...
python scripts/shot.py m_needs=http://localhost:8000/app#/v/<id>/review/needs/0?still --phone
```

- Every state has a URL: `#/v/<id>/capture`, `/fill`, `/fill?replay` (plays the fill again), `/fill?replay=3.4` (frozen at
  3.4 s), `/review/needs/<n>` (the nth decision), `/review/s/<n>` (section n), `/review/s/<n>/<itemId>` (that answer
  selected), `/handover`, `#/proof`. Add `&photo=P02` to open a photo, `?still` to switch motion off for a screenshot.
- `/static/phone.html?/v/<id>/review` shows the app in a phone frame on a big screen.
- Screenshots land in `var/shots/` (not committed). On Windows run `shot.py` from PowerShell.
- Files: `app/static/index.html` (shell), `app.css` (look), `app.js` (scenes). The page reads only `GET /api/visits/{id}`.
