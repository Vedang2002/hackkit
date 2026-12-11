"""Photo sorting accuracy per model on generated visits (each photo was generated for a known slot).

    python scripts/sort_eval.py gpt-5.4-mini gpt-6.2-sol
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config, llm, store  # noqa: E402
from app.checklist import default_checklist  # noqa: E402
from app.pipeline import photos  # noqa: E402

store.init()
cl = default_checklist()
cases = []
for d in sorted((config.DATA_DIR / "lab" / "synth").glob("synth-*")):
    if (d / "visit.json").exists():
        for p in json.loads((d / "visit.json").read_text(encoding="utf-8"))["photos"]:
            cases.append((d / "photos" / p["file"], p["slot_id"]))
for model in sys.argv[1:]:
    t0 = time.time()
    with llm.span(f"sort eval {model}", as_type="chain", session_id="sort-eval", tags=["eval"]):
        res = llm.parallel(lambda c: photos.sort_photo(cl, c[0], model=model), cases, workers=8)
    top1 = sum(r["slot_ids"][:1] == [s] for r, (_, s) in zip(res, cases))
    anyk = sum(s in r["slot_ids"] for r, (_, s) in zip(res, cases))
    print(f"{model}: first choice {top1}/{len(cases)} ({top1/len(cases):.0%}), anywhere {anyk}/{len(cases)} "
          f"({anyk/len(cases):.0%}), {time.time()-t0:.0f}s")
llm.flush()
