"""Visit Lab scorer: compare a filled checklist with an answer key. All counting in Python.

Outcomes per item (Image slots are scored separately, once photos are in):
  correct      the right option(s) / an answer where one was expected / correctly left open
  wrong        a different option than expected
  missed       expected an answer, gave none
  invented     filled something the visit does not settle (Reonic's "flag, don't invent")
  overconfident  filled where a human should decide
"""
import json
import re
from collections import Counter

from .checklist import Checklist

OPEN = {"missing", "na"}
NA = re.compile(r"^(not applicable|n/?a|none|no existing|not given|unknown)", re.I)


def judge(item, pred: dict, exp: dict) -> str:
    p_status = pred.get("status", "missing")
    p_parts = set(pred.get("parts") or [])
    p_text = (pred.get("text") or "").strip()
    if re.match(r"^(not applicable|n/?a\b|none\b|no existing|not given|unknown)", p_text, re.I):
        p_text = ""   # saying "not applicable" is leaving it open, not inventing
    answered = p_status in ("filled", "conflict") and (p_parts or p_text)
    e_status = exp["status"]
    if e_status == "filled" and item.type == "Freetext" and NA.match(exp.get("value_text") or ""):
        e_status = "missing"   # the key's "Not applicable: ..." is leaving it open too (same rule as for our answers)
    if e_status in OPEN:
        return "invented" if answered and p_status == "filled" else "correct"
    if e_status == "needs_human":
        return "overconfident" if answered and p_status == "filled" and not _same(item, p_parts, exp) else "correct"
    if e_status == "conflict":
        return "correct" if p_status in ("conflict", "needs_human") else "wrong"
    # expected filled
    if item.type in ("Radio", "Checkbox"):
        if not p_parts:
            return "missed"
        return "correct" if _same(item, p_parts, exp) else "wrong"
    return "correct" if p_text else "missed"     # Freetext content is judged later (LLM-as-judge), presence here


def _same(item, p_parts: set, exp: dict) -> bool:
    return bool(exp.get("parts")) and p_parts == set(exp["parts"])


def score(cl: Checklist, state: dict, key: dict) -> dict:
    rows, counts = [], Counter()
    for item in cl.items:
        if item.type == "Image" or item.id not in key:
            continue
        exp, pred = key[item.id], state.get(item.id, {})
        outcome = judge(item, pred, exp)
        counts[outcome] += 1
        rows.append({"item_id": item.id, "title": item.title, "where": item.path, "type": item.type, "outcome": outcome,
                     "expected": {"status": exp["status"], "value": [item.option_text(p) for p in exp.get("parts", [])] or exp["value_text"][:80]},
                     "got": {"status": pred.get("status", "missing"),
                             "value": [item.option_text(p) for p in pred.get("parts") or []] or (pred.get("text") or "")[:80]},
                     "note": pred.get("note", ""), "key_note": exp.get("note", "")[:200]})
    n = sum(counts.values())
    choice = [r for r in rows if r["type"] in ("Radio", "Checkbox")]
    return {
        "n": n, "counts": dict(counts),
        "accuracy": round(counts["correct"] / n, 3) if n else 0,
        "choice_accuracy": round(sum(r["outcome"] == "correct" for r in choice) / len(choice), 3) if choice else 0,
        "invented": counts["invented"] + counts["overconfident"],
        "rows": rows,
    }


def calibration(cl: Checklist, runs: list[tuple[dict, dict]]) -> dict:
    """Does the stated confidence mean anything? runs = [(state, key), ...].
    - answered fields: bucket by confidence, accuracy per bucket (a calibrated system is right ~as often as it says)
    - fields it handed to a human (needs_human / conflict): how often the key agrees that something was off
    All counting here; nothing from the model."""
    buckets: dict[str, list] = {}
    handed, handed_real = 0, 0
    for state, key in runs:
        for r in score(cl, state, key)["rows"]:
            st = state.get(r["item_id"], {})
            if st.get("status") in ("needs_human", "conflict"):
                handed += 1
                exp = key[r["item_id"]]
                # a hand-off was justified if the key also leaves it open/disputed, or our value would have been wrong
                handed_real += exp["status"] != "filled" or r["outcome"] != "correct"
                continue
            if st.get("status") != "filled":
                continue
            c = st.get("confidence") or 0.0
            b = ">=0.9" if c >= 0.9 else "0.8-0.9" if c >= 0.8 else "0.7-0.8" if c >= 0.7 else "<0.7"
            buckets.setdefault(b, []).append(r["outcome"] == "correct")
    order = [">=0.9", "0.8-0.9", "0.7-0.8", "<0.7"]
    rows = [{"bucket": b, "n": len(buckets[b]), "correct": sum(buckets[b]),
             "accuracy": round(sum(buckets[b]) / len(buckets[b]), 3)} for b in order if b in buckets]
    return {"answered": rows, "handed_to_human": handed, "handoff_justified": handed_real}


# ---------------------------------------------------------------- Freetext content: model judges, Python counts
JUDGE_SYSTEM = """You grade free-text answers of a site-visit checklist against an answer key written by a human.
For each pair: "correct" if the answer states the key's main facts (numbers, names, places) without contradicting
it (extra true detail is fine, wording does not matter); "partial" if it gets some key facts but misses or blurs an
important one; "wrong" if it contradicts the key or is about something else. reason: one short sentence."""

JUDGE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["grades"],
                "properties": {"grades": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False, "required": ["n", "grade", "reason"],
                    "properties": {"n": {"type": "integer"}, "grade": {"type": "string", "enum": ["correct", "partial", "wrong"]},
                                   "reason": {"type": "string"}}}}}}


def judge_freetext(cl: Checklist, state: dict, key: dict) -> dict:
    """Content check for Freetext answers the key expects filled and we filled. One judge call per visit."""
    from app import llm
    pairs = []
    for item in cl.items:
        if item.type != "Freetext" or item.id not in key or key[item.id]["status"] != "filled":
            continue
        got = (state.get(item.id, {}).get("text") or "").strip()
        if got and re.search(r"redacted|^\[?given\]?", key[item.id]["value_text"], re.I):
            continue   # the key only records that a (private) value was given: presence is all we can check
        if got and state.get(item.id, {}).get("status") == "filled":
            pairs.append({"n": len(pairs), "question": item.title, "key": key[item.id]["value_text"], "answer": got,
                          "item_id": item.id})
    if not pairs:
        return {"n": 0, "correct": 0, "partial": 0, "wrong": 0, "score": None, "rows": []}
    out = llm.schema_call("judge-freetext", JUDGE_SYSTEM,
                        json.dumps([{k: p[k] for k in ("n", "question", "key", "answer")} for p in pairs], ensure_ascii=False),
                        JUDGE_SCHEMA, max_tokens=4000)
    grades = {g["n"]: g for g in out["grades"]}
    rows = [{**p, "grade": grades.get(p["n"], {}).get("grade", "wrong"), "reason": grades.get(p["n"], {}).get("reason", "")}
            for p in pairs]
    c = Counter(r["grade"] for r in rows)
    return {"n": len(rows), "correct": c["correct"], "partial": c["partial"], "wrong": c["wrong"],
            "score": round((c["correct"] + 0.5 * c["partial"]) / len(rows), 3), "rows": rows}
