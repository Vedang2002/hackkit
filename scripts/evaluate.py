"""Run our own test visits through the real pipeline and score every field against the answer we expect.

  python scripts/evaluate.py            # all visits in tests/visits/
  python scripts/evaluate.py becker     # one visit

A test visit is a folder with visit.json (which photos, transcript and notes go in) and expected.json (what must
come out). Photos and transcripts are looked up by name under brief/ (organiser data, not in the repo).
Each run also appears in the app as a visit named "Test · <name>", and the score is saved for the page.
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import checklist as cl  # noqa: E402
from app import config, llm, pipeline, store, visits  # noqa: E402

TESTS, OUT = ROOT / "tests" / "visits", ROOT / "var" / "eval"


def find(name: str) -> Path:
    hits = [p for p in config.BRIEF_DATA_DIR.rglob("*") if p.is_file() and name in p.name and "__MACOSX" not in p.parts]
    if not hits:
        raise FileNotFoundError(f"{name} not found under {config.BRIEF_DATA_DIR}")
    return hits[0]


def judge(want, item: dict) -> str:
    """match | wrong | missed (we expected an answer, got none) | invented (we expected none, got one)."""
    got, shown = item.get("display") or "", (item.get("display") or "").lower()
    if isinstance(want, dict) and "any_of" in want:
        return "match" if any(judge(w, item) == "match" for w in want["any_of"]) else ("wrong" if got else "missed")
    if want is None:
        return "match" if not got or item["status"] in ("missing", "needs_human") else "invented"
    if isinstance(want, dict) and "status" in want:
        return "match" if item["status"] == want["status"] else "wrong"
    if not got:
        return "missed"
    if isinstance(want, dict) and "contains" in want:
        flat = "".join(c for c in shown if c.isalnum())
        return "match" if all("".join(c for c in w.lower() if c.isalnum()) in flat for w in want["contains"]) else "wrong"
    if isinstance(want, list):
        return "match" if sorted(x.strip().lower() for x in got.split(", ")) == sorted(w.lower() for w in want) else "wrong"
    return "match" if shown == str(want).lower() else "wrong"


def run_one(folder: Path, label: str = "") -> dict:
    spec = json.loads((folder / "visit.json").read_text(encoding="utf-8"))
    want = json.loads((folder / "expected.json").read_text(encoding="utf-8"))
    checklist = json.loads((ROOT / "checklists" / f'{spec.get("checklist", "reonic_example.en")}.json').read_text(encoding="utf-8"))
    name = f"{'Bench ' + label if label else 'Test'} · {spec['name']}"
    for old in visits.listing():
        if old["name"] == name:
            visits.delete(old["id"])
    vid = visits.create(name, checklist)["id"]
    files = {}
    for key in spec.get("photos", []):
        files[visits.add_photo(vid, find(key).read_bytes(), key)["id"]] = key
    if spec.get("transcript"):
        t = json.loads(find(spec["transcript"]).read_text(encoding="utf-8"))
        visits.add_source(vid, "transcript", t.get("meetingName") or spec["transcript"], t["segments"])
    for note in spec.get("notes", []):
        visits.add_source(vid, "voice_note", "Voice note", [{"speaker": "Consultant", "text": note}])
    before, t0 = llm.spent(), time.time()
    pipeline.run(vid, "test")
    st, secs, spend = visits.load(vid), round(time.time() - t0, 1), llm.cost(llm.spent(), before)
    if st["stage"] != "done":
        raise RuntimeError(f"{folder.name}: {st.get('error')}")
    comp = cl.compile_checklist(checklist)
    rows = []
    for alias, w in want.get("fields", {}).items():
        f = comp["by_alias"][alias]
        item = st["items"][f["id"]]
        rows.append({"alias": alias, "title": f["title"], "segment": f["segment"], "expected": w, "got": item["display"],
                     "status": item["status"], "result": judge(w, item), "note": item["note"]})
    by_key = {key: pid for pid, key in files.items()}
    for key, slots in want.get("photos", {}).items():
        a = st["photos"][by_key[key]]["analysis"] or {}
        got = [s["alias"] for s in a.get("slots", []) if s["confidence"] >= pipeline.MIN_SLOT_CONF]
        ok = (not got and (not slots or "-" in slots)) or bool(set(slots) & set(got))  # "-" = leaving it unplaced is fine too
        rows.append({"alias": st["photos"][by_key[key]]["alias"], "title": f"Photo: {a.get('subject', '?')}", "segment": "Photo slots",
                     "expected": slots, "got": ", ".join(got), "status": "", "result": "match" if ok else "wrong", "note": ""})
    for words in want.get("flags", []):
        hit = any(all(w.lower() in x["text"].lower() for w in words) for x in st["flags"])
        rows.append({"alias": "flag", "title": "Flag: " + " + ".join(words), "segment": "Flags", "expected": "raised",
                     "got": "raised" if hit else "", "status": "", "result": "match" if hit else "missed", "note": ""})
    for words in want.get("no_flags", []):  # a false alarm is as bad as a miss
        hit = any(all(w.lower() in x["text"].lower() for w in words) for x in st["flags"])
        rows.append({"alias": "flag", "title": "No false flag: " + " + ".join(words), "segment": "Flags", "expected": "not raised",
                     "got": "raised" if hit else "not raised", "status": "", "result": "invented" if hit else "match", "note": ""})
    tally = {k: sum(1 for r in rows if r["result"] == k) for k in ("match", "wrong", "missed", "invented")}
    models = {"photos": config.MODEL_VISION, "conversation": config.MODEL_READ, "audit": config.MODEL_AUDIT,
              "judge": config.MODEL_JUDGE, "small": config.MODEL_FAST}
    if label:  # a benchmark run leaves nothing behind in the app
        visits.delete(vid)
    return {"name": spec["name"], "about": spec.get("about", ""), "visit_id": vid, "seconds": secs,
            "model": " / ".join(dict.fromkeys(models.values())), "models": models, "effort": {k: v for k, v in config.EFFORT.items() if v},
            "tokens": spend["input"] + spend["output"], "calls": spend["calls"], "usd": spend["usd"], "spend": spend,
            "steps": {p["key"]: p.get("seconds") for p in st["progress"]},
            "counts": st["counts"], "tally": tally, "rows": rows, "ran": store.now()}


if __name__ == "__main__":
    store.init()
    OUT.mkdir(parents=True, exist_ok=True)
    only, label = sys.argv[1:], ""
    if "--label" in only:  # benchmark run: results go to var/bench/<label>/, the app's own scores stay as they are
        i = only.index("--label"); label = only[i + 1]; del only[i:i + 2]
        OUT = ROOT / "var" / "bench" / label
        OUT.mkdir(parents=True, exist_ok=True)
    for folder in sorted(p for p in TESTS.iterdir() if (p / "visit.json").exists() and (not only or p.name in only)):
        res = run_one(folder, label)
        (OUT / f"{folder.name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        t = res["tally"]
        print(f"\n=== {res['name']}: {t['match']}/{len(res['rows'])} match · {t['wrong']} wrong · {t['missed']} missed · "
              f"{t['invented']} invented · {res['seconds']}s · {res['calls']} calls · {res['tokens']} tokens · ${res['usd']:.3f} · {res['counts']}")
        for r in res["rows"]:
            if r["result"] != "match":
                print(f"  {r['result'].upper():8} {r['alias']} {r['title'][:46]:46} expected {json.dumps(r['expected'])[:60]} | got {r['got'][:70]!r} [{r['status']}]")
