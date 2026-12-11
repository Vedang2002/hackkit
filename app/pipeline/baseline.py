"""The 'one giant prompt' baseline: the whole transcript + the whole checklist in a single call.

Reonic judges "a real pipeline, not one giant prompt". This lets us measure the difference instead of claiming it.
Same model as the pipeline, same output shape, scored by the same scorer.
"""
import json

from .. import llm
from ..checklist import Checklist
from .transcript import render

SYSTEM = """You fill out an installer's site-visit checklist from the transcript of the home visit.
For every checklist item give your answer. Signatures stay empty. Return every item."""


def schema(cl: Checklist) -> dict:
    return {"type": "object", "additionalProperties": False, "required": ["answers"],
            "properties": {"answers": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "required": ["item_id", "part_ids", "text", "status", "quote"],
                "properties": {
                    "item_id": {"type": "string", "enum": [i.id for i in cl.items]},
                    "part_ids": {"type": "array", "items": {"type": "string",
                                 "enum": sorted({o["id"] for i in cl.items for o in i.options})}},
                    "text": {"type": "string"},
                    "status": {"type": "string", "enum": ["filled", "missing", "conflict", "needs_human"]},
                    "quote": {"type": "string"}}}}}}


def run(cl: Checklist, segments: list) -> dict:
    user = "CHECKLIST\n" + json.dumps([i.brief() for i in cl.items], ensure_ascii=False) + "\n\nTRANSCRIPT\n" + render(segments)
    with llm.span("giant prompt", input={"items": len(cl.items), "segments": len(segments)}) as s:
        out = llm.json_call("giant-prompt", SYSTEM, user, schema(cl), max_tokens=16000)
        s.update(output={"answers": len(out["answers"])})
    state = {}
    for a in out["answers"]:
        item = cl.by_id.get(a["item_id"])
        if not item:
            continue
        parts = [p for p in a["part_ids"] if p in {o["id"] for o in item.options}]
        if item.type == "Radio":
            parts = parts[:1]
        state[item.id] = {"parts": parts, "text": a["text"] if item.type == "Freetext" else "", "files": {},
                          "status": a["status"], "confidence": None,
                          "evidence": [{"type": "transcript", "quote": a["quote"]}] if a["quote"] else [], "history": []}
    return state
