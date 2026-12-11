"""Run the full pipeline on one site visit: transcript (S3-S5) + photos (S1-S2) -> merge (S6) -> checklist + flags.

    python scripts/visit.py data/lab/visits/demo-1.json

A visit file names a transcript and photos (by file name or a unique part of it) under DATA_DIR.
Writes data/lab/results/visit-<name>.json and prints status counts, conflicts and flags.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config, lab, llm, store  # noqa: E402
from app.checklist import default_checklist  # noqa: E402
from app.visits import run_pipeline  # noqa: E402


def main():
    vpath = Path(sys.argv[1])
    v = json.loads(vpath.read_text(encoding="utf-8"))
    store.init()
    cl = default_checklist()
    segments = json.loads((config.DATA_DIR / v["transcript"]).read_text(encoding="utf-8"))["segments"] if v.get("transcript") else []
    imgs = sorted((config.DATA_DIR / "images").iterdir())
    paths = []
    for p in v.get("photos", []):
        hit = [i for i in imgs if p in i.name]
        if len(hit) != 1:
            raise SystemExit(f"photo '{p}' matches {len(hit)} files")
        paths.append(hit[0])
    t0 = time.time()
    with llm.span(f"visit {v['name']}", as_type="chain", input={"visit": v["name"], "photos": len(paths)},
                  session_id=f"visit-{v['name']}", tags=["visit"]) as root:
        res = run_pipeline(cl, segments, paths)
        state, flags, photos, dropped, g = res["state"], res["flags"], res["photos"], res["dropped"], res["gate"]
        root.update(output={"flags": len(flags), "gate": g["say"]})
        url = llm.current_trace_url()
    llm.flush()
    out = {"name": v["name"], "model": config.MODEL, "seconds": round(time.time() - t0, 1), "trace": url,
           "state": state, "flags": flags, "gate": g, "needs": res["needs"], "photos": photos, "dropped": dropped,
           "reonic": cl.to_reonic(state)}
    if v.get("key"):
        key = json.loads((config.DATA_DIR / v["key"]).read_text(encoding="utf-8"))["items"]
        out["score"] = {k: s for k, s in lab.score(cl, state, key).items() if k != "rows"}
    res = config.DATA_DIR / "lab" / "results" / f"visit-{v['name']}.json"
    res.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")

    counts = {}
    for s in state.values():
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    print(f"{v['name']}: {out['seconds']}s  {counts}  trace {url}")
    for k, s in state.items():
        if s["status"] in ("conflict", "needs_human"):
            print(f"  {s['status']:11s} {cl.by_id[k].title[:45]:45s} {s['note'][:110]}")
    for f in flags:
        print(f"  [{f['severity'][0].upper()}] {f['kind']:14s} {(f.get('file') or '')[23:29]} {f['text'][:120]}")
    print(f"GATE safe_to_leave={g['safe_to_leave']} blocking={g['blocking']}")
    for t in g["todo"][:12]:
        print(f"  {t['rank']:2d}. [{t['kind']}] {t['ask'][:110]}")
    if "score" in out:
        print("score vs transcript key:", out["score"])


if __name__ == "__main__":
    main()
