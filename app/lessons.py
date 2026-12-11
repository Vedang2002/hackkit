"""Teach once, fix everywhere: a planner's correction + reason becomes a lesson for that checklist item.

Lessons are read by the conversation step (S4) on every later visit. lesson_impact() re-runs only the calls that
contain the item, on every lab visit that has a known answer, with and without the lesson, and Python compares both
against the answer key: fixed / broke / same, plus any collateral change to the other items in the same call.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import config, lab, llm, store
from .checklist import Checklist

PATH = config.DATA_DIR / "lessons.json"


def load() -> dict:
    return json.loads(PATH.read_text(encoding="utf-8")) if PATH.exists() else {}


def add(item_id: str, lesson: str, source: str = "") -> dict:
    data = load()
    data.setdefault(item_id, []).append({"lesson": lesson.strip(), "source": source, "at": store.now()})
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    return data


def remove(item_id: str) -> None:
    data = load()
    data.pop(item_id, None)
    PATH.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def lab_visits() -> list[tuple[str, list, dict]]:
    """(name, segments, key) for every visit with an answer key: Reonic's transcripts + generated visits."""
    out = []
    for kp in sorted((config.DATA_DIR / "lab" / "answer_keys").glob("transcript-*.json")):
        n = kp.stem.split("-")[1]
        tp = config.DATA_DIR / "transcripts" / f"transcript-{n}.json"
        if tp.exists():
            out.append((kp.stem, json.loads(tp.read_text(encoding="utf-8"))["segments"],
                        json.loads(kp.read_text(encoding="utf-8"))["items"]))
    for d in sorted((config.DATA_DIR / "lab" / "synth").glob("synth-*")):
        if (d / "key.json").exists() and (d / "transcript.json").exists():
            out.append((d.name, json.loads((d / "transcript.json").read_text(encoding="utf-8"))["segments"],
                        json.loads((d / "key.json").read_text(encoding="utf-8"))["items"]))
    return out


def lesson_impact(cl: Checklist, item_id: str) -> dict:
    from .pipeline import reconcile, transcript
    item = cl.by_id[item_id]
    chunk = next(items for b, items in transcript.chunks(cl, 4) if item in items)
    with_l, without_l = load(), {k: v for k, v in load().items() if k != item_id}

    def one(v):
        name, segs, key = v
        roles = transcript.roles_and_scope(segs)
        res = {}
        for label, les in (("before", without_l), ("after", with_l)):
            ans = transcript.answers_for_block(cl, item.block, segs, roles, chunk, lessons=les)
            state, _ = reconcile.verify_answers(cl, ans, segs)
            sc = {r["item_id"]: r["outcome"] for r in lab.score(cl, state, key)["rows"]}
            res[label] = sc
        target = (res["before"].get(item_id), res["after"].get(item_id))
        others = [i.id for i in chunk if i.id != item_id and i.id in res["before"]]
        broke_other = [cl.by_id[i].title for i in others if res["before"][i] == "correct" and res["after"][i] != "correct"]
        fixed_other = [cl.by_id[i].title for i in others if res["before"][i] != "correct" and res["after"][i] == "correct"]
        verdict = ("fixed" if target[0] != "correct" and target[1] == "correct" else
                   "broke" if target[0] == "correct" and target[1] != "correct" else "same")
        return {"visit": name, "before": target[0], "after": target[1], "verdict": verdict,
                "other_broke": broke_other, "other_fixed": fixed_other}

    with llm.span(f"lesson impact: {item.title}", as_type="chain", input={"item": item.title, "lessons": with_l.get(item_id)},
                  session_id="lessons", tags=["lesson"]) as s:
        rows = llm.parallel(one, [v for v in lab_visits() if item_id in v[2]], workers=6)
        summary = {"fixed": sum(r["verdict"] == "fixed" for r in rows), "broke": sum(r["verdict"] == "broke" for r in rows),
                   "same": sum(r["verdict"] == "same" for r in rows),
                   "collateral_broke": sum(len(r["other_broke"]) for r in rows), "visits": len(rows)}
        s.update(output=summary)
    llm.flush()
    return {"item": item.title, "lessons": [x["lesson"] for x in with_l.get(item_id, [])], "summary": summary, "rows": rows}
