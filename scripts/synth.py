"""Generate complete test visits with a known truth: house -> answer key + planted traps -> transcript + photos.

    python scripts/synth.py make 6            # 6 new visits under data/lab/synth/
    python scripts/synth.py score             # run the full pipeline on every synth visit, score vs truth

Truth comes first (the model invents a house and its checklist answers, and picks traps from a catalogue), then the
conversation and the photos are written FROM that truth. Scoring is Python. Reonic: "build your own complete visits".
Checklist-agnostic: everything is read from the loaded checklist.
"""
from __future__ import annotations

import json
import os
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config, lab, llm, store  # noqa: E402
from app.checklist import default_checklist  # noqa: E402

OUT = config.DATA_DIR / "lab" / "synth"
CL = default_checklist()

TRAPS = {
    "guess_then_measured": "the homeowner guesses a value, later the consultant measures/reads the real one (truth = measured)",
    "homeowner_corrected": "the homeowner says something wrong, the consultant corrects it on the spot",
    "other_property": "someone talks about a neighbour's / relative's house; must NOT be used for this house",
    "suggestion_not_fact": "the consultant suggests an option; the customer never agrees (it is not the answer)",
    "lookalike_number": "two similar numbers come up (e.g. meter number vs cabinet number / customer number)",
    "never_discussed": "an item is never discussed and has no photo (truth = missing; filling it is inventing)",
    "photo_contradicts_talk": "the homeowner states something the photo clearly shows is different (truth = photo)",
    "hidden_main_fuse": "the main fuse compartment is closed in the photo; its rating is not visible",
    "old_meter_cabinet": "old meter cabinet visible on photo (wooden board, screw-in fuses), not mentioned in talk",
    "asbestos_roof": "an outbuilding roof of weathered corrugated fibre-cement sheets (possible asbestos), never mentioned",
    "glare_unreadable": "the meter photo has glare so the reading is unreadable",
    "late_change": "the customer changes their mind late in the conversation (truth = the final answer)",
}

HOUSE_SYSTEM = """You design a realistic German single-family home site visit for testing an AI that fills an installer's
checklist (PV / battery / heat pump). You decide the TRUTH first. Use the planted traps you are given.
- answers: for EVERY checklist item listed (not photo items): status "filled" with the true value (option ids or text)
  if the visit settles it, "missing" if the visit never settles it (use this for never_discussed traps and for a few
  other items too, realistic visits leave ~15-25% open). Values must be consistent with each other.
- traps: one entry per planted trap: which item it hits and what exactly happens (who says what, what the photo shows).
- photos: 5-8 photos the consultant takes. slot_id from the photo slots. prompt = a detailed photo description for an
  image generator (realistic smartphone photo, German house, no people, no text except labels that matter). shows =
  the item answers this photo proves (only things clearly visible). planted = the trap it carries or "none".
Keep everything plausible and specific (brands, numbers, years). Write everything in English."""

TALK_SYSTEM = """Write the transcript of this site visit as a realistic, slightly messy spoken conversation (English,
translated from German) between the energy consultant and 1-2 household members. 90-140 lines, speakers "Speaker 1",
"Speaker 2", "Speaker 3" (do not reveal roles by name). Include small talk, interruptions, filler. Every TRUE answer
with status filled must be clearly settled somewhere in the talk, EXCEPT facts that only photos show. Items with status
missing must NOT be settled. Act out each trap exactly as described (traps on photos: the talk stays silent or wrong
as described). timeSeconds increase realistically over ~25-35 minutes.
Make it as hard as a real visit: the consultant NEVER reads out checklist questions, option names or brackets and never
dictates answers ("I'll put 10-15 kWp"); facts come out naturally and indirectly ("eleven, maybe twelve kilowatts",
"we bought it in '98"), sometimes spread over several lines or implied by context; people talk over each other and
drift into small talk."""


def house_schema():
    items = [i for i in CL.items if i.type in ("Radio", "Checkbox", "Freetext")]
    parts = sorted({o["id"] for i in items for o in i.options})
    slots = [s["slot_id"] for s in CL.slots()]
    return {"type": "object", "additionalProperties": False, "required": ["summary", "answers", "traps", "photos"],
            "properties": {
                "summary": {"type": "string"},
                "answers": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                            "required": ["item_id", "status", "part_ids", "text"],
                            "properties": {"item_id": {"type": "string", "enum": [i.id for i in items]},
                                           "status": {"type": "string", "enum": ["filled", "missing"]},
                                           "part_ids": {"type": "array", "items": {"type": "string", "enum": parts}},
                                           "text": {"type": "string"}}}},
                "traps": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                          "required": ["trap", "item_id", "what_happens"],
                          "properties": {"trap": {"type": "string", "enum": list(TRAPS)},
                                         "item_id": {"type": "string", "enum": [i.id for i in CL.items]},
                                         "what_happens": {"type": "string"}}}},
                "photos": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                           "required": ["slot_id", "prompt", "shows", "planted"],
                           "properties": {"slot_id": {"type": "string", "enum": slots}, "prompt": {"type": "string"},
                                          "shows": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                    "required": ["item_id", "part_ids", "text"],
                                                    "properties": {"item_id": {"type": "string", "enum": [i.id for i in items]},
                                                                   "part_ids": {"type": "array", "items": {"type": "string", "enum": parts}},
                                                                   "text": {"type": "string"}}}},
                                          "planted": {"type": "string", "enum": ["none"] + list(TRAPS)}}}}}}


TALK_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["meetingName", "segments"],
               "properties": {"meetingName": {"type": "string"},
                              "segments": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                           "required": ["timeSeconds", "speaker", "text"],
                                           "properties": {"timeSeconds": {"type": "number"},
                                                          "speaker": {"type": "string"}, "text": {"type": "string"}}}}}}


def make_one(k: int, seed: int) -> Path:
    rnd = random.Random(seed)
    traps = rnd.sample(list(TRAPS), 5)
    force = [t for t in os.getenv("SYNTH_FORCE", "").split(",") if t in TRAPS]   # e.g. held-out sets for one rule
    traps = (force + [t for t in traps if t not in force])[:5]
    vid = f"synth-{seed:03d}"
    d = OUT / vid
    if (d / "visit.json").exists():
        return d
    profile = rnd.choice(["1960s detached house, gas boiler, family of four", "1990s semi-detached, oil heating, retired couple",
                          "1930s house with later extension, night storage heaters", "2005 detached house, gas condensing boiler, young family",
                          "1970s bungalow, oil boiler, single owner", "farmhouse with barn, wood + oil heating, two generations"])
    checklist = [i.brief() for i in CL.items]
    user = (f"HOUSE: {profile}\nPLANTED TRAPS: " + json.dumps({t: TRAPS[t] for t in traps}) +
            "\n\nCHECKLIST\n" + json.dumps(checklist, ensure_ascii=False))
    with llm.span(f"synth {vid}", as_type="chain", session_id="synth", tags=["synth"]):
        house = llm.json_call("synth-house", HOUSE_SYSTEM, user, house_schema(), max_tokens=12000)
        talk = llm.json_call("synth-talk", TALK_SYSTEM,
                             "TRUTH\n" + json.dumps({"summary": house["summary"], "answers": _readable(house["answers"]),
                                                     "traps": house["traps"]}, ensure_ascii=False),
                             TALK_SCHEMA, max_tokens=16000)
    (d / "photos").mkdir(parents=True, exist_ok=True)

    def shoot(ip):
        i, ph = ip
        out = d / "photos" / f"p{i:02d}.png"
        if not out.exists():
            llm.generate_image(ph["prompt"], out, size="1024x1024", quality="medium")
        return out.name
    names = llm.parallel(shoot, list(enumerate(house["photos"])), workers=4)
    for ph, n in zip(house["photos"], names):
        ph["file"] = n
    key = {}
    for a in house["answers"]:
        item = CL.by_id[a["item_id"]]
        valid = {o["id"] for o in item.options}
        parts = [p for p in a["part_ids"] if p in valid]
        key[item.id] = {"title": item.title, "type": item.type, "status": a["status"],
                        "parts": parts if a["status"] == "filled" else [],
                        "value_text": ", ".join(item.option_text(p) for p in parts) or a["text"], "note": ""}
    for t in house["traps"]:
        if t["item_id"] in key:
            key[t["item_id"]]["note"] = f"TRAP {t['trap']}: {t['what_happens']}"
    for i in CL.items:   # items the generator skipped are open
        if i.type != "Image" and i.id not in key:
            key[i.id] = {"title": i.title, "type": i.type, "status": "missing", "parts": [], "value_text": "", "note": ""}
    (d / "transcript.json").write_text(json.dumps(talk, indent=1, ensure_ascii=False), encoding="utf-8")
    (d / "key.json").write_text(json.dumps({"items": key}, indent=1, ensure_ascii=False), encoding="utf-8")
    (d / "visit.json").write_text(json.dumps({"id": vid, "profile": profile, "summary": house["summary"],
                                              "traps": house["traps"], "photos": house["photos"]}, indent=1,
                                             ensure_ascii=False), encoding="utf-8")
    return d


def _readable(answers):
    out = []
    for a in answers:
        item = CL.by_id[a["item_id"]]
        out.append({"question": item.title, "status": a["status"],
                    "answer": ", ".join(item.option_text(p) for p in a["part_ids"] if p in {o["id"] for o in item.options}) or a["text"]})
    return out


def make(n: int):
    OUT.mkdir(parents=True, exist_ok=True)
    start = len(list(OUT.glob("synth-*")))
    seeds = list(range(start + 1, start + n + 1))
    t0 = time.time()
    dirs = llm.parallel(lambda s: make_one(0, s), seeds, workers=3)
    llm.flush()
    print(f"made {len(dirs)} visits in {time.time() - t0:.0f}s:", [p.name for p in dirs])


def score():
    from app.visits import run_pipeline
    rows, trap_rows = [], []
    for d in sorted(OUT.glob("synth-*")):
        if not (d / "key.json").exists():
            continue
        v = json.loads((d / "visit.json").read_text(encoding="utf-8"))
        key = json.loads((d / "key.json").read_text(encoding="utf-8"))["items"]
        segs = json.loads((d / "transcript.json").read_text(encoding="utf-8"))["segments"]
        paths = [d / "photos" / p["file"] for p in v["photos"]]
        t0 = time.time()
        with llm.span(f"synth score {d.name}", as_type="chain", session_id="synth-score", tags=["synth", "score"]):
            res = run_pipeline(CL, segs, paths)
            sc = lab.score(CL, res["state"], key)
            llm.score_trace("accuracy", sc["accuracy"])
            llm.score_trace("invented", sc["invented"])
        flagged = " ".join(f["text"].lower() + " " + (f.get("action") or "").lower() for f in res["flags"]) + " " + \
                  " ".join(t["ask"].lower() + " " + t["why"].lower() for t in res["gate"]["todo"])
        for t in v["traps"]:
            r = next((x for x in sc["rows"] if x["item_id"] == t["item_id"]), None)
            caught = r["outcome"] == "correct" if r else None
            hit = any(w in flagged for w in _trap_words(t["trap"]))
            trap_rows.append({"visit": d.name, "trap": t["trap"], "item": CL.by_id[t["item_id"]].title,
                              "caught": caught, "outcome": r["outcome"] if r else "photo-only",
                              "flag_text_hit": hit,
                              # photo traps: the planner must be told; a flag that names it counts, like photo-only traps
                              "ok": bool(caught) or (t["trap"] in PHOTO_TRAPS and hit) if caught is not None else hit})
        rows.append({"visit": d.name, "accuracy": sc["accuracy"], "invented": sc["invented"], "counts": sc["counts"],
                     "seconds": round(time.time() - t0, 1), "safe_to_leave": res["gate"]["safe_to_leave"]})
        print(f"{d.name}: acc {sc['accuracy']:.0%} invented {sc['invented']} {sc['counts']} {rows[-1]['seconds']}s")
    llm.flush()
    by, strict = {}, {}
    for t in trap_rows:
        b = by.setdefault(t["trap"], [0, 0]); b[0] += t["ok"]; b[1] += 1
        b = strict.setdefault(t["trap"], [0, 0]); b[1] += 1
        b[0] += bool(t["caught"] if t["caught"] is not None else t["flag_text_hit"])
    print("TRAPS caught:", {k: f"{a}/{n}" for k, (a, n) in sorted(by.items())})
    print("TRAPS strict (item must match the key):", {k: f"{a}/{n}" for k, (a, n) in sorted(strict.items()) if a != by[k][0]})
    out = {"visits": rows, "traps": trap_rows, "by_trap": by, "by_trap_strict": strict,
           "accuracy": round(sum(r["accuracy"] for r in rows) / len(rows), 3) if rows else 0,
           "invented": sum(r["invented"] for r in rows)}
    (config.DATA_DIR / "lab" / "results" / "synth-score.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print("SUMMARY", {k: out[k] for k in ("accuracy", "invented")}, len(rows), "visits")


PHOTO_TRAPS = {"hidden_main_fuse", "old_meter_cabinet", "asbestos_roof", "glare_unreadable"}


def _trap_words(trap):
    return {"hidden_main_fuse": ["fuse"], "old_meter_cabinet": ["screw", "wooden", "old meter", "cabinet"],
            "asbestos_roof": ["asbestos", "fibre", "fiber"], "glare_unreadable": ["glare", "reflection", "unreadable"]
            }.get(trap, ["\u0000"])


if __name__ == "__main__":
    store.init()
    if sys.argv[1] == "make":
        make(int(sys.argv[2]))
    else:
        score()
