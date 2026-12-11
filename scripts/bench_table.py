"""Table of the benchmark runs in var/bench/: score, time, cost per set-up. Written by scripts/bench.sh."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
rows = []
for d in sorted((ROOT / "var" / "bench").iterdir()):
    res = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("*.json"))]
    if not res or (len(sys.argv) > 1 and d.name not in sys.argv[1:]):
        continue
    t = {k: sum(r["tally"][k] for r in res) for k in ("match", "wrong", "missed", "invented")}
    n = sum(len(r["rows"]) for r in res)
    longest = max(res, key=lambda r: r["seconds"])
    rows.append((d.name, res[0]["model"], f'{t["match"]}/{n}', t["wrong"], t["missed"], t["invented"],
                 " + ".join(f'{r["tally"]["match"]}/{len(r["rows"])}' for r in res), f'{longest["seconds"]:.0f}s',
                 f'${sum(r["usd"] for r in res):.2f}', f'{sum(r["spend"]["reasoning"] for r in res) // 1000}k',
                 f'{100 * sum(r["spend"]["cached"] for r in res) // max(1, sum(r["spend"]["input"] for r in res))}%'))
head = ("set-up", "models", "score", "wrong", "missed", "invented", "per visit", "slowest", "cost", "reasoning", "cached")
widths = [max(len(str(r[i])) for r in rows + [head]) for i in range(len(head))]
for r in [head] + rows:
    print("  ".join(str(c).ljust(w) for c, w in zip(r, widths)))
