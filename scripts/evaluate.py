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


IMAGES = (".jpg", ".jpeg", ".png", ".webp")


class Waiting(Exception):
    """The visit is written, but its photos have not been generated yet."""


def find(name: str, folder: Path | None = None) -> Path:
    """A file of a test visit: first in the visit's own folder (photos/<name>*, or the file itself), then in brief/."""
    if folder is not None:
        if (folder / name).is_file():
            return folder / name
        own = [p for p in sorted((folder / "photos").glob("*")) if p.name.startswith(name) and p.suffix.lower() in IMAGES]
        if own:
            return own[0]
        if (folder / "image_prompts.md").exists():
            raise Waiting(name)
    hits = [p for p in config.BRIEF_DATA_DIR.rglob("*") if p.is_file() and name in p.name and "__MACOSX" not in p.parts]
    if not hits:
        raise FileNotFoundError(f"{name} not found in {folder} or under {config.BRIEF_DATA_DIR}")
    return hits[0]


def judge(want, item: dict) -> str:
    """match | wrong | missed (we expected an answer, got none) | invented (we expected none, got one)."""
    got, shown = item.get("display") or "", (item.get("display") or "").lower()
    if isinstance(want, dict) and "from" in want:  # the answer must come from that kind of source (message, voice_note, photo…)
        rest = want["is"] if "is" in want else {k: v for k, v in want.items() if k != "from"}
        seen = any(e["type"] == want["from"] and not e.get("superseded") for e in item.get("evidence", []))
        return judge(rest, item) if seen or judge(rest, item) != "match" else "wrong"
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
        if any("".join(c for c in w.lower() if c.isalnum()) in flat for w in want.get("not", [])):
            return "wrong"  # e.g. the corrected number is there, but so is the one that was taken back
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
        files[visits.add_photo(vid, find(key, folder).read_bytes(), key)["id"]] = key
    if spec.get("transcript"):
        t = json.loads(find(spec["transcript"], folder).read_text(encoding="utf-8"))
        visits.add_source(vid, "transcript", t.get("meetingName") or spec["transcript"], t["segments"])
    for note in spec.get("notes", []):
        visits.add_source(vid, "voice_note", "Voice note", [{"speaker": "Consultant", "text": note}])
    for name in spec.get("messages", []):  # emails or chat messages from the homeowner: one line, one segment
        lines = (folder / name).read_text(encoding="utf-8").splitlines()
        visits.add_source(vid, "message", "Email from the homeowner", [{"speaker": "Homeowner", "text": x} for x in lines if x.strip()])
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
    bare, signed = [], [f["title"] for f in comp["fields"] if f["type"] == "Signature" and f["id"] in st["items"]]
    for f in comp["fields"]:  # minimum goal 2: every answer shows where it comes from
        it = st["items"].get(f["id"]) or {}
        if f["fillable"] and it.get("value") not in (None, "", [], {}) and not [e for e in it.get("evidence", []) if not e.get("superseded")]:
            bare.append(f["title"])
    rows.append({"alias": "all", "title": "Every answer has its evidence, signatures stay empty", "segment": "Evidence", "expected": "0 without",
                 "got": f"{len(bare)} without, {len(signed)} signed", "status": "", "result": "wrong" if bare or signed else "match",
                 "note": "; ".join(bare + signed)[:300]})
    for key, hide in (("shown", False), ("hidden", True)):  # show / hide conditions of the checklist
        for alias in want.get(key, []):
            f = comp["by_alias"][alias]
            ok = (f["id"] in st.get("hidden", [])) == hide
            rows.append({"alias": alias, "title": f'{"Hidden" if hide else "Shown"} by its condition: {f["title"]}', "segment": f["segment"],
                         "expected": key, "got": key if ok else ("shown" if hide else "hidden"), "status": "", "result": "match" if ok else "wrong", "note": ""})
    by_key = {key: pid for pid, key in files.items()}
    for key, slots in want.get("photos", {}).items():
        a = st["photos"][by_key[key]]["analysis"] or {}
        got = [s["alias"] for s in a.get("slots", []) if s["confidence"] >= pipeline.MIN_SLOT_CONF]
        ok = (not got and (not slots or "-" in slots)) or bool(set(slots) & set(got))  # "-" = leaving it unplaced is fine too
        rows.append({"alias": st["photos"][by_key[key]]["alias"], "title": f"Photo: {a.get('subject', '?')}", "segment": "Photo slots",
                     "expected": slots, "got": ", ".join(got), "status": "", "result": "match" if ok else "wrong", "note": ""})
    for key, words in want.get("photo_issues", {}).items():  # the photo quality check: blur, glare, a finger in the frame
        p = st["photos"][by_key[key]]
        found = " ".join((p["analysis"] or {}).get("issues", [])).lower()
        miss = [w for w in words if not any(alt in found for alt in w.split("|"))]  # "dark|blur": either will do
        rows.append({"alias": p["alias"], "title": "Bad photo noticed: " + ", ".join(words), "segment": "Photo quality", "expected": words,
                     "got": found, "status": "", "result": "missed" if miss else "match", "note": ""})
    for words in want.get("flags", []):
        hit = any(all(w.lower() in x["text"].lower() for w in words) for x in st["flags"])
        rows.append({"alias": "flag", "title": "Flag: " + " + ".join(words), "segment": "Flags", "expected": "raised",
                     "got": "raised" if hit else "", "status": "", "result": "match" if hit else "missed", "note": ""})
    everything = " ".join(str(it.get("display") or "") for it in st["items"].values()).lower() + " " + " ".join(x["text"].lower() for x in st["flags"])
    for word in want.get("nowhere", []):  # small talk, other people's houses, the radio: none of it may end up on the checklist
        rows.append({"alias": "noise", "title": f'Kept out of the checklist: "{word}"', "segment": "Noise", "expected": "absent",
                     "got": "present" if word.lower() in everything else "absent", "status": "",
                     "result": "invented" if word.lower() in everything else "match", "note": ""})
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
    if "--fields" in only:  # the F.. and S.. numbers that expected.json uses, for one checklist
        i = only.index("--fields")
        c = cl.compile_checklist(json.loads((ROOT / "checklists" / f'{only[i + 1] if len(only) > i + 1 else "reonic_example.en"}.json').read_text(encoding="utf-8")))
        for f in c["fields"]:
            if f["fillable"]:
                print(f'{f["alias"]} {f["type"]:8} {f["segment"][:28]:28} {f["title"][:50]:50} ' + " | ".join(
                    [o["text"] for o in f.get("options", [])] + [f'{s["alias"]} = {s["title"]}' for s in f.get("slots", [])])[:120])
        sys.exit(0)
    if "--label" in only:  # benchmark run: results go to var/bench/<label>/, the app's own scores stay as they are
        i = only.index("--label"); label = only[i + 1]; del only[i:i + 2]
        OUT = ROOT / "var" / "bench" / label
        OUT.mkdir(parents=True, exist_ok=True)
    for folder in sorted(p for p in TESTS.iterdir() if (p / "visit.json").exists() and (not only or p.name in only)):
        need = [k for k in json.loads((folder / "visit.json").read_text(encoding="utf-8")).get("photos", [])]
        try:
            for k in need:
                find(k, folder)
        except Waiting:
            have = len([p for p in (folder / "photos").glob("*") if p.suffix.lower() in IMAGES]) if (folder / "photos").exists() else 0
            print(f"\n=== {folder.name}: waiting for its photos ({have} of {len(need)} in tests/visits/{folder.name}/photos/, see image_prompts.md)")
            continue
        res = run_one(folder, label)
        (OUT / f"{folder.name}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        t = res["tally"]
        print(f"\n=== {res['name']}: {t['match']}/{len(res['rows'])} match · {t['wrong']} wrong · {t['missed']} missed · "
              f"{t['invented']} invented · {res['seconds']}s · {res['calls']} calls · {res['tokens']} tokens · ${res['usd']:.3f} · {res['counts']}")
        for r in res["rows"]:
            if r["result"] != "match":
                print(f"  {r['result'].upper():8} {r['alias']} {r['title'][:46]:46} expected {json.dumps(r['expected'])[:60]} | got {r['got'][:70]!r} [{r['status']}]")
