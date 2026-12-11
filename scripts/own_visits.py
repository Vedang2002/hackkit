"""Score our own scenario visits (tests/visits/<name>.zip) against their expected.json.

    python scripts/own_visits.py            # all zips
    python scripts/own_visits.py aydin

expected.json uses short codes: F01.. = checklist items in order (signatures skipped), S01.. = photo slots in order.
A field expectation is: "Option" | ["Option", ..] | null (must stay open) | {"contains": [..], "not": [..]} |
{"status": ..} | {"is": .., "from": ..} | {"any_of": [..]}. Voice notes and messages go in as extra segments.
All counting is done here in Python.
"""
import json
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config, lab, llm, store  # noqa: E402
from app.checklist import default_checklist  # noqa: E402
from app.visits import run_pipeline  # noqa: E402

SRC = config.ROOT / "tests" / "visits"
WORK = config.DATA_DIR / "lab" / "own"
IMG = {".jpg", ".jpeg", ".png", ".webp"}
CL = default_checklist()
FIELDS = {f"F{n:02d}": i for n, i in enumerate((i for i in CL.items if i.type != "Signature"), 1)}
SLOTS = {s["slot_id"]: f"S{n:02d}" for n, s in enumerate(CL.slots(), 1)}


def unpack(name: str) -> tuple[Path, list]:
    """Extract the zip; photos in the order they were made (numbered names, else the time they were saved)."""
    d = WORK / name
    with zipfile.ZipFile(SRC / f"{name}.zip") as z:
        z.extractall(WORK)
        pics = [i for i in z.infolist() if Path(i.filename).suffix.lower() in IMG]
    pics.sort(key=lambda i: Path(i.filename).stem if Path(i.filename).stem.isdigit() else "%04d%02d%02d%02d%02d%02d" % i.date_time)
    return d, [WORK / i.filename for i in pics]


def sentences(text: str, speaker: str, t0: float) -> list:
    return [{"speaker": speaker, "timeSeconds": t0 + k, "text": s}
            for k, s in enumerate(x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", text) if x.strip())]


def segments(d: Path, visit: dict) -> list:
    segs = json.loads((d / visit["transcript"]).read_text(encoding="utf-8"))["segments"] if visit.get("transcript") else []
    for note in visit.get("notes", []):
        segs += sentences(note, "Consultant (voice note)", (segs[-1]["timeSeconds"] + 5) if segs else 0)
    for m in visit.get("messages", []):
        segs += sentences((d / m).read_text(encoding="utf-8"), "Homeowner (written message)", (segs[-1]["timeSeconds"] + 5) if segs else 0)
    return segs


def has(text: str, token: str) -> bool:
    if token.isdigit():   # "2" must not match "12" or "2026"
        return bool(re.search(rf"(?<!\d){re.escape(token)}(?!\d)", text))
    squash = lambda s: re.sub(r"[\s\-.]", "", s.lower())
    return token.lower() in text.lower() or squash(token) in squash(text)


def meets(item, st: dict, exp) -> bool:
    status = st.get("status", "missing")
    text = (st.get("text") or "").strip()
    options = [item.option_text(p) for p in st.get("parts") or []]
    answered = status == "filled" and (options or (text and not lab.NA.match(text)))
    if exp is None:
        return not answered
    if isinstance(exp, str):
        return status == "filled" and options == [exp]
    if isinstance(exp, list):
        return status == "filled" and sorted(options) == sorted(exp)
    if "any_of" in exp:
        return any(meets(item, st, e) for e in exp["any_of"])
    if "is" in exp:
        return meets(item, st, exp["is"])
    if "status" in exp:
        return status == exp["status"] if exp["status"] != "missing" else not answered
    value = text + " " + " ".join(options)
    return bool(answered) and all(has(value, t) for t in exp.get("contains", [])) and not any(has(value, t) for t in exp.get("not", []))


def shown(item, st: dict) -> str:
    v = ", ".join(item.option_text(p) for p in st.get("parts") or []) or (st.get("text") or "")
    return f"{st.get('status', 'missing')}: {v[:70]}" if v else st.get("status", "missing")


def score(name: str) -> dict:
    d, paths = unpack(name)
    visit = json.loads((d / "visit.json").read_text(encoding="utf-8"))
    exp = json.loads((d / "expected.json").read_text(encoding="utf-8"))
    with llm.span(f"own visit {name}", as_type="chain", session_id="own-visits", tags=["own", "score"]):
        res = run_pipeline(CL, segments(d, visit), paths)
    state, by_file = res["state"], {p["file"]: p for p in res["photos"]}
    order = {f"{n:02d}": by_file.get(p.name, {}) for n, p in enumerate(paths, 1)}
    flag_texts = [(f["text"] + " " + (f.get("action") or "")).lower() for f in res["flags"]] + \
                 [(t["ask"] + " " + t["why"]).lower() for t in res["gate"]["todo"]]
    checks = []   # (kind, what, ok, detail)
    for code, e in exp.get("fields", {}).items():
        item = FIELDS[code]; st = state.get(item.id, {})
        checks.append(("field", f"{code} {item.title[:45]}", meets(item, st, e), f"want {json.dumps(e, ensure_ascii=False)[:70]} | got {shown(item, st)}"))
    for no, want in exp.get("photos", {}).items():
        got = [SLOTS[s] for s in order[no].get("slot_ids", [])]
        checks.append(("photo", f"photo {no} slot", (got[0] if got else "-") in want, f"want {want} | got {got or ['-']}"))
    for no, pats in exp.get("photo_issues", {}).items():
        p = order[no]
        seen = " ".join(p.get("issues", [])) + ("" if p.get("usable", True) else " unusable")
        for pat in pats:
            checks.append(("issue", f"photo {no} is {pat}", bool(re.search(pat, seen)), f"got {seen or 'no issue'}"))
    for words in exp.get("flags", []):
        checks.append(("flag", f"warns about {'+'.join(words)}", any(all(w.lower() in t for w in words) for t in flag_texts), ""))
    for words in exp.get("no_flags", []):
        checks.append(("no_flag", f"no warning about {'+'.join(words)}", not any(all(w.lower() in t for w in words) for t in flag_texts), ""))
    answers = " ".join((s.get("text") or "") + " " + (s.get("note") or "") for s in state.values()) + " " + " ".join(flag_texts)
    for w in exp.get("nowhere", []):
        checks.append(("nowhere", f"'{w}' appears nowhere", w.lower() not in answers.lower(), ""))
    ok = sum(c[2] for c in checks)
    print(f"{name}: {ok}/{len(checks)} checks pass  ({visit['name']})")
    for kind, what, good, detail in checks:
        if not good:
            print(f"   FAIL {kind:8} {what} | {detail}")
    return {"visit": name, "name": visit["name"], "passed": ok, "total": len(checks),
            "by_kind": {k: [sum(c[2] for c in checks if c[0] == k), sum(c[0] == k for c in checks)] for k in dict.fromkeys(c[0] for c in checks)},
            "failed": [{"kind": k, "what": w, "detail": dt} for k, w, g, dt in checks if not g]}


if __name__ == "__main__":
    store.init()
    names = sys.argv[1:] or sorted(p.stem for p in SRC.glob("*.zip"))
    rows = [score(n) for n in names]
    llm.flush()
    kinds = {}
    for r in rows:
        for k, (a, n) in r["by_kind"].items():
            b = kinds.setdefault(k, [0, 0]); b[0] += a; b[1] += n
    out = {"visits": rows, "passed": sum(r["passed"] for r in rows), "total": sum(r["total"] for r in rows), "by_kind": kinds}
    (config.DATA_DIR / "lab" / "results" / "own-visits.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print("BY KIND", {k: f"{a}/{n}" for k, (a, n) in kinds.items()})
    print(f"SUMMARY {out['passed']}/{out['total']} checks pass on {len(rows)} visits")
