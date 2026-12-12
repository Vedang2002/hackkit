"""Test lab: run the real pipeline on visits whose right answers we fixed in advance, and score every field.

  python scripts/lab_run.py synth            # the 20 generated visits (photos + conversation, 5 planted traps each)
  python scripts/lab_run.py reonic           # Reonic's 3 transcripts against our answer keys
  python scripts/lab_run.py synth-013 ...    # single visits

Generated visits live in data/lab/synth/<id>/ (visit.json, transcript.json, key.json, photos/), answer keys for
Reonic's transcripts in data/lab/answer_keys/. data/ is git-ignored (organiser data stays out of the repo).
Writes data/lab/results/lab-<set>.json, and for the generated set data/lab/results/synth-score.json (the landing
page reads it through /api/lab). Every visit is one Langfuse trace with accuracy and invented-answer scores.
Visits 13-20 were never used to tune anything: they are reported separately as held-out.
"""
import json
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_tmp = Path(tempfile.mkdtemp(prefix="lab-"))  # test runs never show up among the app's visits
os.environ.update({"DB_PATH": str(_tmp / "t.db"), "VISITS_DIR": str(_tmp / "visits"), "WATCH_SECONDS": "0"})

from app import config, llm, pipeline, store, visits  # noqa: E402
from lab.checklist import Checklist  # noqa: E402
from lab.score import score as score_state  # noqa: E402

LAB = config.DATA_DIR / "lab"
RESULTS = LAB / "results"
CHECKLIST_FILE = ROOT / "checklists" / "reonic_example.en.json"
HELD_OUT_FROM = 13  # synth-013 .. synth-020: generated after the last prompt change, never tuned on
PHOTO_TRAPS = {"hidden_main_fuse", "old_meter_cabinet", "asbestos_roof", "glare_unreadable"}
# The trap catalogue of scripts/synth.py, in plain words for the pages that show the results.
TRAP_NAMES = {
    "asbestos_roof": "Asbestos in an old roof", "old_meter_cabinet": "An outdated meter cabinet",
    "hidden_main_fuse": "Main fuse behind a closed cover", "photo_contradicts_talk": "A photo that contradicts the talk",
    "other_property": "Talk about a different house", "homeowner_corrected": "The homeowner corrects themselves",
    "guess_then_measured": "A guess, measured later", "lookalike_number": "Two numbers that look alike",
    "glare_unreadable": "A photo too blurry or glary to read", "suggestion_not_fact": "A suggestion, not a fact",
    "never_discussed": "Something nobody mentioned", "late_change": "A change of mind at the end"}
TRAP_WORDS = {"hidden_main_fuse": ["fuse"], "old_meter_cabinet": ["screw", "wooden", "old meter", "cabinet"],
              "asbestos_roof": ["asbestos", "fibre", "fiber"],
              "glare_unreadable": ["glare", "reflection", "unreadable", "blur", "not readable", "retake"]}


def as_scorer_state(st: dict, cl: Checklist) -> dict:
    """The pipeline's items -> the scorer's {parts, text, status} per item."""
    out = {}
    for iid, it in st["items"].items():
        item = cl.by_id.get(iid)
        if not item:
            continue
        val = it.get("value")
        parts = [val] if item.type == "Radio" and isinstance(val, str) else (
            [str(v) for v in val] if item.type == "Checkbox" and isinstance(val, list) else [])
        text = val if item.type == "Freetext" and isinstance(val, str) else ""
        out[iid] = {"parts": parts, "text": text, "status": it.get("status"), "confidence": it.get("confidence")}
    return out


def told_the_planner(st: dict) -> str:
    """Everything the planner is shown as a warning: flags, open points, and the notes on each field."""
    bits = [json.dumps(st.get("flags", []), ensure_ascii=False), json.dumps(st.get("gaps", []), ensure_ascii=False)]
    bits += [str(it.get("note") or "") for it in st["items"].values()]
    return " ".join(bits).lower()


def load_visit(name: str) -> tuple[list, list, dict, list, str]:
    """segments, photo paths, answer key, traps, kind"""
    if name.startswith("transcript-"):
        segs = json.loads((config.DATA_DIR / "transcripts" / f"{name}.json").read_text(encoding="utf-8"))["segments"]
        key = json.loads((LAB / "answer_keys" / f"{name}.json").read_text(encoding="utf-8"))["items"]
        return segs, [], key, [], "reonic"
    d = LAB / "synth" / name
    v = json.loads((d / "visit.json").read_text(encoding="utf-8"))
    segs = json.loads((d / "transcript.json").read_text(encoding="utf-8"))["segments"]
    key = json.loads((d / "key.json").read_text(encoding="utf-8"))["items"]
    return segs, [d / "photos" / p["file"] for p in v["photos"]], key, v.get("traps", []), "synth"


def one(name: str, cl: Checklist, raw: dict) -> dict:
    segs, photos, key, traps, kind = load_visit(name)
    vid = visits.create(f"Lab · {name}", raw)["id"]
    visits.add_source(vid, "transcript", "conversation", segs)
    for p in photos:
        visits.add_photo(vid, p.read_bytes(), p.name)
    t0 = time.time()
    with llm.span(f"lab {name}", as_type="chain", session_id=f"lab-{kind}", tags=["lab", kind]):
        pipeline.run(vid)
        st = visits.load(vid)
        if st.get("stage") != "done":
            return {"visit": name, "error": st.get("error") or st.get("stage")}
        sc = score_state(cl, as_scorer_state(st, cl), key)
        llm.score_trace("accuracy", sc["accuracy"])
        llm.score_trace("invented", sc["invented"])
        url = llm.trace_url()
    told = told_the_planner(st)
    trap_rows = []
    for t in traps:
        r = next((x for x in sc["rows"] if x["item_id"] == t["item_id"]), None)
        caught = r["outcome"] == "correct" if r else None
        hit = any(w in told for w in TRAP_WORDS.get(t["trap"], ["\u0000"]))
        trap_rows.append({"visit": name, "trap": t["trap"], "item": cl.by_id[t["item_id"]].title if t["item_id"] in cl.by_id else t["item_id"],
                          "outcome": r["outcome"] if r else "photo-only", "caught": caught, "flag_text_hit": hit,
                          # a photo trap counts when the planner is told about it, like a photo-only trap
                          "ok": (bool(caught) or (t["trap"] in PHOTO_TRAPS and hit)) if caught is not None else hit})
    return {"visit": name, "kind": kind, "held_out": kind == "synth" and int(name.split("-")[1]) >= HELD_OUT_FROM,
            "accuracy": sc["accuracy"], "invented": sc["invented"], "counts": sc["counts"],
            "seconds": round(time.time() - t0, 1), "trace": url, "traps": trap_rows,
            "misses": [{k: x.get(k) for k in ("item_id", "title", "outcome", "expected", "got")}
                       for x in sc["rows"] if x["outcome"] != "correct"],
            "open_points": sum(len(v) for v in pipeline.open_points(vid).values())}


def summarise(rows: list) -> dict:
    ok = [r for r in rows if "error" not in r]
    by, strict = {}, {}
    for t in [t for r in ok for t in r["traps"]]:
        b = by.setdefault(t["trap"], [0, 0]); b[0] += t["ok"]; b[1] += 1
        b = strict.setdefault(t["trap"], [0, 0]); b[1] += 1
        b[0] += bool(t["caught"] if t["caught"] is not None else t["flag_text_hit"])
    avg = lambda rs: round(sum(r["accuracy"] for r in rs) / len(rs), 3) if rs else None
    held = [r for r in ok if r.get("held_out")]
    return {"models": {k: getattr(config, k) for k in ("MODEL_VISION", "MODEL_READ", "MODEL_AUDIT", "MODEL_JUDGE", "MODEL_FAST")
                       if hasattr(config, k)}, "visits": ok,
            "errors": [r for r in rows if "error" in r],
            "accuracy": avg(ok), "invented": sum(r["invented"] for r in ok),
            "held_out": {"n": len(held), "accuracy": avg(held), "invented": sum(r["invented"] for r in held)},
            "by_trap": by, "by_trap_strict": strict, "trap_names": {k: TRAP_NAMES.get(k, k.replace("_", " ")) for k in by},
            "seconds_avg": round(sum(r["seconds"] for r in ok) / len(ok), 1) if ok else None,
            "at": time.strftime("%Y-%m-%d %H:%M")}


LEDGER = ROOT / "var" / "lab-spend.json"  # test runs use a throwaway database, so their spend is kept here


def _ledger() -> dict:
    return json.loads(LEDGER.read_text(encoding="utf-8")) if LEDGER.exists() else {}


def main(args: list[str]) -> None:
    store.init()
    today = time.strftime("%Y-%m-%d")
    if llm.spent_last_hour() >= config.HOURLY_USD_CAP:  # every model call checks this too
        sys.exit(f"The last hour's spend reached ${config.HOURLY_USD_CAP:.2f} (HOURLY_USD_CAP). Not running.")
    raw = json.loads(CHECKLIST_FILE.read_text(encoding="utf-8"))
    cl = Checklist.load(CHECKLIST_FILE)
    if args == ["synth"]:
        names, label = sorted(d.name for d in (LAB / "synth").glob("synth-*") if (d / "key.json").exists()), "synth"
    elif args == ["reonic"]:
        names, label = [f"transcript-{n}" for n in (1, 2, 3)], "reonic"
    else:
        names, label = args, "adhoc"
    before = llm.spent()
    with ThreadPoolExecutor(max_workers=int(os.getenv("LAB_WORKERS", "4"))) as ex:
        rows = []
        for r in ex.map(llm.in_context(lambda n: one(n, cl, raw)), names):
            rows.append(r)
            print(r["visit"], r.get("error") or f'{r["accuracy"]:.1%} invented {r["invented"]} {r["seconds"]}s', flush=True)
    llm.flush()
    out = summarise(rows)
    usd = llm.cost(llm.spent(), before)["usd"]
    out["usd_avg"] = round(usd / max(1, len(out["visits"])), 3)
    led = _ledger(); led[today] = round(led.get(today, 0) + usd, 3)
    LEDGER.parent.mkdir(parents=True, exist_ok=True); LEDGER.write_text(json.dumps(led), encoding="utf-8")
    print(f"spent ${usd:.2f} on this run, ${led[today]:.2f} on tests today, ${llm.spent_last_hour():.2f} in the last hour "
          f"(cap ${config.HOURLY_USD_CAP:.2f}/h)")
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"lab-{label}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    if label == "synth":
        (RESULTS / "synth-score.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print("SUMMARY", label, {k: out[k] for k in ("accuracy", "invented", "held_out", "seconds_avg", "usd_avg")})
    print("TRAPS", {k: f"{a}/{n}" for k, (a, n) in sorted(out["by_trap"].items())})
    print("TRAPS strict", {k: f"{a}/{n}" for k, (a, n) in sorted(out["by_trap_strict"].items())})


if __name__ == "__main__":
    main(sys.argv[1:] or ["synth"])
