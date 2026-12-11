"""Transcript steps. S3: who is who, and which parts are about something else. S4: typed claims per checklist block.

Each claim says HOW it is known (measured, corrected, stated, guess, hearsay, suggestion, wish, about another house…).
The model only reads and labels; picking the answer is done in Python (reconcile.py).
"""
import json

from .. import llm
from ..checklist import Checklist

KINDS = ["measured", "corrected", "stated", "wish", "guess", "hearsay", "suggestion",
         "other_property", "other_person", "small_talk"]
ROLES = ["consultant", "homeowner", "household_member", "other", "unknown"]


def fmt_time(t: float) -> str:
    return f"{int(t // 60):02d}:{int(t % 60):02d}"


def render(segments: list) -> str:
    return "\n".join(f"[{i}] {fmt_time(s['timeSeconds'])} {s['speaker']}: {s['text']}" for i, s in enumerate(segments))


# ---------------------------------------------------------------- S3 roles + scope
ROLES_SYSTEM = """You read the transcript of a home visit by an energy consultant (solar, battery, heat pump).
Identify each speaker's role from what they say (not from the label order).
Then list passages that are NOT about this house and this household's plans: talk about another property the
homeowner owns, a neighbour's or relative's house, a reference video or story about another customer, the
consultant's other projects, or pure small talk. Only list passages that could be mistaken for facts about this house.
Segment numbers are the [n] at the start of each line."""

ROLES_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["speakers", "out_of_scope"],
    "properties": {
        "speakers": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["label", "role", "name", "evidence_segment"],
            "properties": {"label": {"type": "string"}, "role": {"type": "string", "enum": ROLES},
                           "name": {"type": "string"}, "evidence_segment": {"type": "integer"}}}},
        "out_of_scope": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["from_segment", "to_segment", "about", "kind"],
            "properties": {"from_segment": {"type": "integer"}, "to_segment": {"type": "integer"},
                           "about": {"type": "string"},
                           "kind": {"type": "string", "enum": ["other_property", "other_person", "reference_story", "small_talk"]}}}},
    },
}


def roles_and_scope(segments: list) -> dict:
    with llm.span("S3 roles + scope", input={"segments": len(segments)}) as s:
        out = llm.json_call("transcript-roles", ROLES_SYSTEM, render(segments), ROLES_SCHEMA)
        s.update(output=out)
    return out


# ---------------------------------------------------------------- S4 claims per block
CLAIMS_SYSTEM = """You extract evidence for a checklist from the transcript of a home visit (energy consultant + homeowner).
You do NOT fill the checklist. You list every statement that bears on one of the given checklist items, and you label
HOW it is known. Rules:
- One claim per statement. If the answer changes during the conversation (a guess later measured, a homeowner
  corrected by the consultant, "as soon as possible" later revised), list BOTH claims, each with its own segment.
- kind: measured (measured or read off a device/document on site), corrected (explicitly replaces an earlier statement),
  stated (said as fact), wish (what the customer wants), guess ("I think", "maybe", "about", estimates),
  hearsay (someone else said / "apparently"), suggestion (the consultant proposes something; not a fact about the
  house), other_property / other_person (about another house or person than this household's), small_talk.
- about_this_house: false if it is about another property, another person's house, or a reference story.
- quote: copy the exact words from the cited segment (verbatim, 3 to 25 words). segment_ids: the [n] numbers.
- part_ids: for Radio/Checkbox items the option id(s) this statement supports; for Image items the slot id if the
  consultant says he takes that photo (kind "stated"); empty for Freetext.
- text: for Freetext items a short answer in English (numbers with units); otherwise a 3-10 word gist.
- Never guess an option the transcript does not support. If nothing is said about an item, give no claim for it.
Speakers (from a previous step): {roles}
Passages flagged as not about this house: {scope}"""


def claims_schema(items) -> dict:
    item_ids = [i.id for i in items]
    part_ids = sorted({o["id"] for i in items for o in i.options}) or ["none"]
    return {
        "type": "object", "additionalProperties": False, "required": ["claims"],
        "properties": {"claims": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["item_id", "part_ids", "text", "segment_ids", "quote", "speaker_role", "kind", "about_this_house"],
            "properties": {
                "item_id": {"type": "string", "enum": item_ids},
                "part_ids": {"type": "array", "items": {"type": "string", "enum": part_ids}},
                "text": {"type": "string"},
                "segment_ids": {"type": "array", "items": {"type": "integer"}},
                "quote": {"type": "string"},
                "speaker_role": {"type": "string", "enum": ROLES},
                "kind": {"type": "string", "enum": KINDS},
                "about_this_house": {"type": "boolean"},
            }}}},
    }


def claims_for_block(cl: Checklist, block: int, segments: list, roles: dict) -> list:
    items = [i for i in cl.block_items(block) if i.type in ("Radio", "Checkbox", "Freetext", "Image")]
    if not items:
        return []
    system = CLAIMS_SYSTEM.replace("{roles}", json.dumps(roles.get("speakers", []))) \
                          .replace("{scope}", json.dumps(roles.get("out_of_scope", [])))
    user = ("CHECKLIST ITEMS (block: " + cl.blocks[block] + ")\n" + json.dumps([i.brief() for i in items], ensure_ascii=False)
            + "\n\nTRANSCRIPT\n" + render(segments))
    with llm.span(f"S4 claims: {cl.blocks[block]} #{block}", input={"items": len(items)}) as s:
        out = llm.json_call("transcript-claims", system, user, claims_schema(items), max_tokens=12000)
        s.update(output={"claims": len(out["claims"])})
    for c in out["claims"]:
        c["block"] = block
        c["source"] = "transcript"
    return out["claims"]


def extract(cl: Checklist, segments: list) -> dict:
    """S3 then S4 for every block in parallel. Returns {roles, claims}."""
    roles = roles_and_scope(segments)
    blocks = sorted({i.block for i in cl.items})
    parts = llm.parallel(lambda b: claims_for_block(cl, b, segments, roles), blocks)
    return {"roles": roles, "claims": [c for p in parts for c in p]}
