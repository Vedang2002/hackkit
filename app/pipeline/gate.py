"""S7 which photos this house needs (model) + S8 the "Before you leave" gate (Python ranks).

The model only judges applicability from the answers so far ("no solar thermal" -> its photos are not needed).
Python decides what blocks leaving and in which order.
"""
from __future__ import annotations

import json

from .. import config, llm
from ..checklist import Checklist

NEEDS_SYSTEM = """You help a solar / heat pump installer finish a site visit checklist. Given the answers so far and
the photo items of the checklist, decide for each photo item whether THIS house needs it.
needed=false only when the answers make it clearly irrelevant (e.g. the house has no such system, the thing does not
exist, the customer does not want that product). When unsure, needed=true. reason: one short sentence citing the
answer that decides it."""


def needs_schema(items) -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["photos"],
            "properties": {"photos": {"type": "array", "items": {
                "type": "object", "additionalProperties": False, "required": ["item_id", "needed", "reason"],
                "properties": {"item_id": {"type": "string", "enum": [i.id for i in items]},
                               "needed": {"type": "boolean"}, "reason": {"type": "string"}}}}}}


def answers_summary(cl: Checklist, state: dict) -> list:
    out = []
    for i in cl.items:
        if i.type == "Image":
            continue
        st = state.get(i.id, {})
        val = ", ".join(i.option_text(p) for p in st.get("parts", [])) or st.get("text", "")
        out.append({"block": i.block_name, "question": i.title, "answer": val or None, "status": st.get("status", "missing")})
    return out


def photo_needs(cl: Checklist, state: dict) -> dict:
    """{item_id: {"needed": bool, "reason": str}} for every Image item."""
    items = [i for i in cl.items if i.type == "Image"]
    if not items:
        return {}
    user = ("ANSWERS\n" + json.dumps(answers_summary(cl, state), ensure_ascii=False) + "\n\nPHOTO ITEMS\n" +
            json.dumps([{"item_id": i.id, "block": i.block_name, "title": i.title,
                         "slots": [o["title"] for o in i.options]} for i in items], ensure_ascii=False))
    with llm.span("S7 which photos are needed", input={"photo_items": len(items)}) as s:
        out = llm.json_call("photo-needs", NEEDS_SYSTEM, user, needs_schema(items), max_tokens=3000,
                            model=config.MODEL_FAST)
        s.update(output=out)
    return {p["item_id"]: {"needed": p["needed"], "reason": p["reason"]} for p in out["photos"]}


def apply_needs(cl: Checklist, state: dict, needs: dict) -> dict:
    """Photo items that are not needed and have no photo become 'na' (Python decides)."""
    for item_id, n in needs.items():
        st = state.get(item_id)
        if st and not n["needed"] and not any(st.get("files", {}).values()) and not st.get("locked"):
            st.update(status="na", note=f"Not needed: {n['reason']}", confidence=0.0)
    return state


# ---------------------------------------------------------------- S8 gate: what must happen before leaving
# Lower = more urgent. Only things fixable on site go to the gate; the rest stays a flag for the planner.
RANK = {"conflict": 0, "hidden": 1, "photo": 2, "retake": 3, "question": 4, "needs_human": 5}


def _questions_first(cl: Checklist, todo: list) -> list:
    """An open question in the same checklist segment as a missing photo is asked first: its answer may make the
    photo unnecessary (e.g. "Is there a solar thermal system?" before "photograph the solar thermal system")."""
    def seg(t):
        i = cl.by_id.get(t.get("item_id"))
        return (i.block, i.segment) if i else None
    out, moved = [], set()
    for t in todo:
        if t["kind"] == "photo":
            for q in todo:
                if q["kind"] in ("question", "needs_human") and id(q) not in moved and seg(q) == seg(t):
                    out.append(q)
                    moved.add(id(q))
        if id(t) not in moved:
            out.append(t)
            moved.add(id(t))
    return out


def gate(cl: Checklist, state: dict, flags: list) -> dict:
    todo = []
    seen_items = set()
    for f in flags:
        if f.get("item_id") and state.get(f["item_id"], {}).get("locked"):
            continue   # the planner already decided this one
        if f["kind"] == "conflict":
            todo.append({"kind": "conflict", "item_id": f["item_id"], "file": f.get("file"),
                         "ask": f"Settle: {f['text']}", "why": "Photo and conversation disagree."})
            seen_items.add(f["item_id"])
        elif f["kind"] == "hidden" and state.get(f["item_id"], {}).get("status") != "filled":
            item = cl.by_id[f["item_id"]]
            todo.append({"kind": "hidden", "item_id": item.id, "file": f.get("file"),
                         "ask": f"Make it visible and photograph: {item.title}", "why": f["text"]})
            seen_items.add(item.id)
        elif f["kind"] == "fix" and not f.get("resolved_by"):
            todo.append({"kind": "hidden", "item_id": f.get("item_id"), "file": f.get("file"),
                         "ask": f["action"], "why": f["text"]})
        elif f["kind"] == "retake":
            todo.append({"kind": "retake", "item_id": f["item_id"], "file": f.get("file"),
                         "ask": f"Retake: {f['text'].split(':')[0]}", "why": f["text"]})
    for item in cl.items:
        st = state.get(item.id, {})
        if item.id in seen_items or st.get("status") in ("filled", "na") or st.get("locked"):
            continue
        if item.type == "Image":
            missing = [o["title"] for o in item.options if o.get("required") and not st.get("files", {}).get(o["id"])]
            if missing:
                todo.append({"kind": "photo", "item_id": item.id, "file": None,
                             "ask": "Take photo: " + "; ".join(missing), "why": "Required photo is missing."})
        elif st.get("status") == "conflict":
            todo.append({"kind": "conflict", "item_id": item.id, "file": None,
                         "ask": f"Settle: {item.title}", "why": st.get("note", "")})
        elif st.get("status") == "needs_human":
            todo.append({"kind": "needs_human", "item_id": item.id, "file": None,
                         "ask": f"Confirm: {item.title}", "why": st.get("note", "")})
        elif item.required:
            todo.append({"kind": "question", "item_id": item.id, "file": None,
                         "ask": f"Ask: {item.title}", "why": "Required and not answered yet."})
    todo.sort(key=lambda t: RANK[t["kind"]])
    todo = _questions_first(cl, todo)
    for n, t in enumerate(todo, 1):
        t["rank"] = n
        t["title"] = cl.by_id[t["item_id"]].title if t.get("item_id") in cl.by_id else ""
    blocking = [t for t in todo if t["kind"] in ("conflict", "hidden", "photo", "question")]
    return {"safe_to_leave": not blocking, "blocking": len(blocking), "todo": todo,
            "say": todo[0]["ask"] if todo else "All done. Safe to leave."}
