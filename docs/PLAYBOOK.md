# Hackathon playbook: problem chosen → stage

K = kickoff, D = submission deadline. The times below are an example for a ~24 h hack.
**Your real times:** run `/timeline <start> to <deadline>, <pitch min>` at kickoff. It writes `docs/TIMELINE.md` for any length (2 h sprint to 3-day marathon), scales every milestone, keeps freeze and submit buffers sane, and never schedules a milestone at night.
Every phase ends in a **gate**: a yes/no check. Missing a gate means cut scope, not "work faster".

| Length | Profile | What changes |
|---|---|---|
| ≤ 8 h | sprint | 1 screen, `general` agent, 4-slide deck, interviews only if mentors walk past, status every 45 min |
| 8–30 h | standard | everything below; one night with sleep shifts |
| > 30 h | marathon | day 1 = thin slice + all interviews; day 2 = deepen + re-scope once; two full rehearsals |

## Roles (fix at K, write names into AGENTS.md)
| Role | Owns | Does NOT do |
|---|---|---|
| Product lead | BRIEF/DECISIONS/INTERVIEWS/PITCH docs, interviews, the story, final say on scope | Write core code |
| Agent engineer | `app/agent.py`, `app/agents/*`, `app/tools.py`, prompts | UI polish |
| Data engineer | Ingest, parsing messy files, the hidden findings, numbers behind the pitch | Deck |
| Frontend / design | UI, the demo moment, deck visuals, screenshots | Backend |
| Deploy + demo | `main` always live, demo video, README, submission form, backup laptop | New features after freeze |

With 4 people, merge Deploy into Frontend. Only the product lead edits `docs/*.md` (avoids merge conflicts); others send lines via `/log`.

## Phase 1 · Understand (K → K+1 h · 0–4%)
- Everyone drops every file into `brief/` and the team drive. Read the challenge PDF yourself; don't only trust the summary.
- Product lead runs `/ingest`, then `/timeline`. Team reads `docs/BRIEF.md` aloud together (10 min), fixes errors, commits.
- Book every mentor / customer slot immediately (they run out). `/interview-prep <name, role>` for each.
- Data engineer opens the actual data: file count, formats, what looks wrong. Two concrete oddities by K+1 h.
- Agent engineer points `DATA_ARCHIVE_URL` / `DATA_DIR` at the data, `POST /api/sync`, one dry run on real files.
- **Gate:** everyone can say the problem, the 3 things that decide the score, and the deadline, without looking.

## Phase 2 · Choose (K+1 h → K+1.5 h · 4–6%)
- `/scope` → 3 directions. 15-minute discussion, then the product lead decides. No vote loops.
- Pick the direction with the best **demo moment** and the clearest **money number**, not the most features.
- Before any code, write in `docs/PITCH.md`: the one-line pitch, the 30-second problem, the single demo moment, the number the customer cares about. If you can't, the direction is wrong.
- `/scope <chosen>` → task plan + NOT DOING list in `docs/DECISIONS.md`.
- **Gate:** NOT DOING list has at least 5 items. Tasks are under 2 h each and have owners.

## Phase 3 · Thin slice (K+1.5 h → K+5 h · 6–20%)
Data in → agent acts → UI shows it → deployed URL. Ugly is fine.
- Agent engineer: 2–4 challenge tools in `app/tools.py`; edit or add roles in `app/agents/`. First real run on real data.
- Data engineer: parse the messiest important files; hunt the hidden contradiction (organisers almost always plant some). Log each with source.
- Frontend: replace the generic page with the one screen the demo needs: the answer, the evidence, the one-click human decision.
- Deploy owner: live URL works with real data; secrets set; `make check` green on `main`.
- Product lead: first interviews; log quotes in `INTERVIEWS.md` the same hour.
- Every builder works through `/feature <task>`; small PRs, merged within the hour.
- **Gate (hard):** a stranger can open the URL, click once and see an agent do something real. If not, cut to the smallest version that passes.

## Phase 4 · Deepen and learn (K+5 h → K+14 h · 20–58%)
- Status check every 3 h: `/status` (10 min, standing). Re-plan from what is actually done.
- Build the **wow moment**: the finding nobody else will have, the agent acting on its own (mail, escalation, reaction to a new data drop), the human approving in one click.
- Make every number in the demo come from data or an interview, never from a hardcoded value (judges ask).
- Use interview answers immediately: one quote should change the product, and the pitch says how.
- Prove robustness: turn on `WATCH_SECONDS` + `AUTO_RUN_ON_DROP` if the organisers release data during the hack.
- Night: sleep in shifts. The presenter sleeps at least 4–5 h. Nobody codes alone after 02:00 without pushing every 30 min.
- **Gate (K+14 h):** demo path works end to end three times in a row on the deployed URL.

## Phase 5 · Story lock (D−8 h → D−4 h · 67–83%)
- `/pitch` → storyline, numbers table with sources, demo script, slide outline.
- Deck built in parallel by product lead + designer. Code continues, but only on the demo path.
- Take screenshots of every demo step now (backup slides).
- Second round of interviews if available: test the price and the number ("Would you pay X for this?").
- **Gate:** full pitch run-through, timed, with the live demo, once.

## Phase 6 · Freeze (D−3 h → D−1 h · 87–96%)
- **D−3 h feature freeze.** Only bug fixes on the demo path. New ideas go into the "next steps" slide.
- D−3 h: record the demo video (2 takes max, screen + voice; trim to the limit). Upload it immediately.
- D−2.5 h: `/judge-qa` → fix every false or unsourced claim; assign who answers each question.
- D−2 h: `/ship-check`. README final (what, how to run, architecture, URL, video, team).
- D−1.5 h: `/polish` on the UI: wording, defaults, empty states, the decision moment.
- **Gate:** `/ship-check` all PASS.

## Phase 7 · Submit (D−1 h)
- Submit at D−1 h, not D−5 min (forms break, uploads stall). Then re-open the submission and check every link from a phone.
- Tag the commit: `git tag submitted && git push --tags`.

## Phase 8 · Before stage
- Rehearse 3 times, timed, with the clicker and the actual laptop. Cut until it fits with 15 s spare.
- Q&A drill: one person fires the `/judge-qa` questions; answers in 2 sentences max.
- Demo hygiene: fresh browser profile, notifications off, zoom 125%, logged in, data reset to the demo state, URL opened 5 min before (free hosting sleeps), video downloaded locally as backup, laptop charged plus a second laptop ready.
- Agree in advance: who drives, who talks, who answers business vs technical questions, what happens if the demo fails (switch to video without apologising).

## Pitch structure (3 min + 2 min Q&A; scale for other lengths)
| Time | Slide | Content |
|---|---|---|
| 0:00–0:10 | Title | Name + one line: what it does for whom. No team slide on stage (backup only). |
| 0:10–0:30 | Problem | The customer's pain in their words: a real quote with a real name from your interviews. |
| 0:30–0:45 | The truth | The one surprising number your system found ("system says 0, reality says 35,400"). |
| 0:45–2:15 | Live demo | Agent does real work: reads messy data → finds → acts (mail/escalation) → human approves in one click. Narrate outcomes, not clicks. |
| 2:15–2:40 | Business | What it saves (sourced number), price, who else has the problem, how you reach them. |
| 2:40–2:55 | Close | Why now / why you. One memorable last line. |
| Backups | after "Thank you" | Architecture, autonomy/safety rules, findings with sources, tech depth (files read, cost), team. |

Rules for the deck: one message per slide; titles are sentences; every number has a source or is labelled an assumption; quotes are only from people you actually spoke to; no slogans with typos or slang; update the live numbers right before going on stage.

## What judges almost always ask
1. What does this cost the customer today, and where does that number come from?
2. Is anything hardcoded? What happens when new data arrives?
3. What does the agent do on its own, and what happens when it is wrong?
4. Who else would pay for this, and how much?
5. What did you learn from the customer that isn't in the brief?
6. How is this different from what the sponsor already does?
7. What does it cost to run?

## Lessons from START Hack Munich 2026
- Setup ate hours → this kit. Deploy a hello-world before the event.
- Quotes on slides were credited to people who hadn't said them → only cite `INTERVIEWS.md`.
- Retail-price assumptions inflated the money number → show the conservative figure first, upside second.
- The headline slide had a stale timestamp → refresh live numbers right before stage.
- "How much of the shortage do you actually fix?" had no ready answer → always know recovered vs. remaining.

## Lessons from The Next Experiment, Munich, 1 Dec 2026 (Marvel Fusion challenge: won it; 2nd overall)
Simulation-optimisation challenge: design a fusion target + laser pulse in a Fortran code (MULTI-IFE), scored on the organisers' re-run. What won it: a sourced physics idea per step, a search that picks the next run, and every final number re-verified exactly as the jury scores it.

**What worked (keep doing)**
- Read the source paper(s) first, turn them into a small set of physics-shaped knobs with ranges, then let Bayesian optimisation (GP + expected improvement + trust region) do the rest. The kit's `suggest_next_experiments` idea scaled to ~2,000 runs.
- Big jumps came from hypotheses, not more search (ramp pulse, then a tungsten pusher layer: +40%). When the best stops moving, add a new idea, don't add runs.
- Two people + one AI helper in parallel from minute one: one owns "run the simulator and score it", the other the search engine and UI, joined by one function contract (`evaluate(design) -> {status, score, metrics}`).
- Search coarse, verify exact: cheap low-resolution runs for the search, finalists re-run at the organisers' exact settings. The exact numbers were 3–4% higher; never submit a number you haven't reproduced their way.
- An independent rule checker that reads the final file back like an organiser, plus a ±5% robustness test. Both became pitch lines ("keeps 99% of its score").
- Log every run with who proposed it (`sobol`, `bo`, `human`, `robustness`) and every decision in `DECISIONS.md` with the time. That gave a journey chart (0.21 → 1.30) and honest answers to "how did you get this?".
- Ask the organisers early about grey zones (intensity, banned materials). One message, an answer within minutes, a decision logged.

**What hurt (fix next time)**
- The submission format arrived at 15:48 for a 16:00 deadline (Tally form, public repo, deck needing problem / solution / tech-stack slides, no commits after) → at kickoff ask "how exactly do we hand in?" and put it in `BRIEF.md`; `/ship-check` must have it by D−2 h.
- The deadline was 16:00 by the organisers, not 16:15 as on the event page → confirm the deadline in person at kickoff.
- Windows Smart App Control blocks any self-compiled binary (not only new pip wheels), and it took ~20 min to work out → decide at setup: WSL2, a Linux box, or SAC off.
- ~50 Python worker processes each reserved OpenBLAS buffers for every CPU thread: 40 GB of commit memory and random crashes → set `OPENBLAS_NUM_THREADS=1` (and `OMP_`/`MKL_`) for any multi-process job.
- Several processes writing one SQLite file → "database is locked" crashes. Retry writes with backoff and a 120 s busy timeout, or one writer process.
- Legacy codes fail silently (MULTI read only 80 characters per input line; integrated energy as power×dt and overshot on steep ramps) → cross-check every input against what the code reports back (energy in = energy reported) before trusting a single result.
- Search ranges we set early quietly capped the winners → audit "is any best value sitting at a limit we invented?" every couple of hours and widen.
- Uneven effort across sub-tasks (one wavelength got 700 runs, others 400) → watch fairness; the jury ranks every placement equally.
- The first deck was a report: too much text, two palettes, a chart without axes, slogan-style lines → one idea per slide, one palette, axes and units on every chart, plain human sentences. Make it in the last 90 minutes, not the last 20.
- A pitch is 3 min: never run the LLM agent live (it takes 2–3 min). Run the demo question beforehand and show the finished trace.
- A teammate's better-but-unverified design arrived too late to verify → agree on a verification cut-off time and present such results as future scope.

**Numbers to remember**: an LLM agent question cost ~$0.25 (≈8 GPT-5 calls); the simulations were the expensive part (~6 CPU-hours on one laptop).
