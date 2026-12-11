# Hackathon pipeline: which command, when

The same order every event. **K** = hacking starts, **D** = submission deadline. `/timeline` turns these into real clock times.
Example (CSEE, Dec 2026): K = Fri 15:00, D = Sat 23:59.

## The night before
1. Clone the private kit into a new event folder: `git clone https://github.com/Vedang2002/hackkit "d:\AI\HackIT\<Event>\kit"`
2. `.\kit setup` → add the API key to `.env` → `.\kit check` → `.\kit live` (must print LIVE TEST PASSED)
3. Put everything known about the event (event page, partner research) into `brief\event_page.txt`
4. Pack: laptop, charger, adapters, headphones, phone hotspot (+ sleeping kit if overnight). Join the Discord.

## The order of commands

| When | Command | What it does |
|---|---|---|
| **At kickoff** | (ask the organisers) | **How exactly do we hand in? Exact deadline? Pre-built code allowed? Team size?** Photograph every challenge slide. |
| **K** | **`/ingest`** | Reads everything in `brief\` and writes `docs/BRIEF.md`: problem, rules, judging, hand-in, open questions |
| K | **`/timeline <start> to <deadline>, <pitch minutes>`** | Real clock times for every phase (e.g. `/timeline 2026-12-11 15:00 to 2026-12-12 23:59, 3`) |
| K + 0.5 h | **`/scope`** | 3 directions scored against the judging criteria → pick one → task plan split per person |
| Before any mentor / partner talk | **`/interview-prep <name>, <role>`** | 3 sharp questions grounded in the data |
| After each talk | **`/log interview <what they said>`** | Real quotes for the pitch |
| **All build time** | **`/feature <what to build>`** | One piece on its own branch → checks → PR |
| Anytime | **`/log decision …`** · **`/log assumption …`** · **`/log not-doing …`** · **`/log number …`** | Decisions and numbers with sources, in the right doc |
| **Every ~3 h** | **`/status`** | Progress vs. plan, what to cut, who does what next |
| **D − 8 h** | **`/pitch`** | Storyline, demo script, slide outline, every number sourced. **Start the deck now, not at the end.** |
| **D − 3 h** | Feature freeze | No new features, only fixes on the demo path |
| **D − 2.5 h** | **`/ship-check`** | Every hand-in item PASS / FAIL (public repo, deck sections, submission form, results reproduced the jury's way) |
| D − 2.5 h | **`/judge-qa`** | The jury's hard questions, with honest answers and who answers |
| **D − 1.5 h** | **`/polish`** | UI and wording pass |
| **D − 1 h** | **`/ship-check`** again | Final pass, then **submit at D − 30 min at the latest** |
| Before stage | rehearse 3× | Run the agent demo question beforehand, show the finished trace |
| **After the event** | write lessons back | Add "Lessons from <event>" to `hackkit/docs/PLAYBOOK.md`, port generic improvements, commit + push hackkit |

```
night before → clone kit · setup · check · live
kickoff      → ask hand-in + deadline → /ingest → /timeline → /scope
build        → /feature (repeat) · /log (anytime) · /status (every 3 h) · /interview-prep before talks
D − 8 h      → /pitch
D − 3 h      → freeze
D − 2.5 h    → /ship-check + /judge-qa
D − 1.5 h    → /polish
D − 1 h      → /ship-check → submit by D − 30 min
after        → lessons into hackkit PLAYBOOK → push
```

## Claude Code shortcuts

| Key / command | Use it for |
|---|---|
| `Esc` | Stop Claude mid-answer |
| `Shift + Tab` | Plan mode: Claude plans, you approve, then it codes (big features) |
| `@path/to/file` | Point Claude at a specific file |
| `/clear` | Fresh start after a feature is merged (faster, cheaper) |
| `/compact` | Shrink a long conversation instead of clearing |
| `/model` | Strongest model for `/scope`, `/judge-qa` and hard bugs |
| `/cost` or `/usage` | Check spend |
| `Ctrl + C` twice | Quit |

**Editor:** any VS Code-based editor works (VS Code, Antigravity). Open the event's `kit` folder, then run `claude` in its terminal. Use one coding agent at a time on the same files.

## The rules that won before
- Ask about hand-in format and the exact deadline at kickoff (they differed from the event page last time).
- Split the work from minute one; join the halves with one simple function contract.
- Verify every claimed number the way the jury will measure it.
- One idea per slide, one palette, labelled chart axes, plain human sentences.
- Never run a slow AI agent live on stage.
- Details and history: `docs/PLAYBOOK.md`.
