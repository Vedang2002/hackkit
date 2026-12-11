"""Visit Lab scorer: compare a filled checklist with an answer key. All counting in Python.

Outcomes per item (Image slots are scored separately, once photos are in):
  correct      the right option(s) / an answer where one was expected / correctly left open
  wrong        a different option than expected
  missed       expected an answer, gave none
  invented     filled something the visit does not settle (Reonic's "flag, don't invent")
  overconfident  filled where a human should decide
"""
import re
from collections import Counter

from .checklist import Checklist

OPEN = {"missing", "na"}


def judge(item, pred: dict, exp: dict) -> str:
    p_status = pred.get("status", "missing")
    p_parts = set(pred.get("parts") or [])
    p_text = (pred.get("text") or "").strip()
    if re.match(r"^(not applicable|n/?a\b|none\b|no existing|not given|unknown)", p_text, re.I):
        p_text = ""   # saying "not applicable" is leaving it open, not inventing
    answered = p_status in ("filled", "conflict") and (p_parts or p_text)
    e_status = exp["status"]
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
