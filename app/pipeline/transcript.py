"""Transcript steps. S3: who is who, and which parts are about something else. S4: typed claims per checklist block.

Each claim says HOW it is known (measured, corrected, stated, guess, hearsay, suggestion, wish, about another house…).
The model only reads and labels; picking the answer is done in Python (reconcile.py).
"""
import json
import os

from .. import config, llm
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
Anything on or in THIS building is about this house, also when it belongs to a tenant, another flat or another
occupant of the same building: do not list it.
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


def roles_and_scope(segments: list, model: str | None = None) -> dict:
    with llm.span("S3 roles + scope", input={"segments": len(segments)}) as s:
        out = llm.json_call("transcript-roles", ROLES_SYSTEM, render(segments), ROLES_SCHEMA,
                            model=model or config.MODEL_FAST)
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


def extract(cl: Checklist, segments: list, roles_model: str | None = None) -> dict:
    """S3 then S4 for every block in parallel. Returns {roles, claims}."""
    roles = roles_and_scope(segments, roles_model)
    blocks = sorted({i.block for i in cl.items})
    parts = llm.parallel(lambda b: claims_for_block(cl, b, segments, roles), blocks)
    return {"roles": roles, "claims": [c for p in parts for c in p]}


# ---------------------------------------------------------------- v3: answer + history per block
ANSWER_SYSTEM = """You fill one section of an installer's site-visit checklist from the transcript of the home visit
(energy consultant + homeowner). Read the whole conversation before answering: people guess, correct themselves,
talk about other houses and other people, and the consultant makes suggestions that are not facts about the house.

For EVERY item in the section return one answer:
- part_ids: the chosen option id(s) for Radio/Checkbox (Radio: at most one). Empty if not settled.
- planner_lessons on an item: rules a planner taught after correcting earlier visits. Follow them.
- text: for Freetext the answer itself (numbers with units). If the value was not actually given
  (e.g. "will send it later"), leave text empty. For open "more information / anything else / other wishes" fields
  the planner was not there: keep EVERY relevant fact said about that topic (ages, years, sizes, quantities, brands,
  who lives there, what exists today vs what is proposed, constraints) as a compact list separated by "; ". Do not
  drop facts to be short.
- status: filled (the conversation settles it, explicitly or clearly from context), missing (not settled / not
  discussed / only knowable from photos or documents), needs_human (evidence is only a guess or hearsay, or two
  options are both true and the item allows only one), conflict (two credible statements disagree and nothing resolves it).
- Items that are judged by looking at the photos themselves (e.g. photo quality) are "missing" here: photos are
  checked in a separate step.
- history: the statements that led to the answer, in time order, including earlier ones that were later replaced.
  Each with segment_ids, a VERBATIM quote (3-25 words copied from that segment), the speaker_role, and kind:
  measured | corrected | stated | wish | guess | hearsay | suggestion | other_property | other_person.
  Empty if nothing was said.
- note: one short sentence a planner needs (why it changed, what is uncertain), or empty.
- A number or identifier answers only the question about the object it was read from. A number read off a
  different object (even a neighbouring or enclosing one) does not answer the question: leave that item missing.
- Equipment on or in this building counts for questions about what exists here, also when a tenant or another
  occupant of the same building owns it. A neighbour's or relative's building does not.
Never invent a value the conversation does not support.
Speakers (from a previous step): {roles}
Passages flagged as not about this house: {scope}"""


def answers_schema(items) -> dict:
    return {
        "type": "object", "additionalProperties": False, "required": ["answers"],
        "properties": {"answers": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["item_id", "part_ids", "text", "status", "history", "note"],
            "properties": {
                "item_id": {"type": "string", "enum": [i.id for i in items]},
                "part_ids": {"type": "array", "items": {"type": "string",
                             "enum": sorted({o["id"] for i in items for o in i.options}) or ["none"]}},
                "text": {"type": "string"},
                "status": {"type": "string", "enum": ["filled", "missing", "needs_human", "conflict"]},
                "note": {"type": "string"},
                "history": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["segment_ids", "quote", "speaker_role", "kind", "part_ids", "text"],
                    "properties": {
                        "segment_ids": {"type": "array", "items": {"type": "integer"}},
                        "quote": {"type": "string"},
                        "speaker_role": {"type": "string", "enum": ROLES},
                        "kind": {"type": "string", "enum": [k for k in KINDS if k != "small_talk"]},
                        "part_ids": {"type": "array", "items": {"type": "string",
                                     "enum": sorted({o["id"] for i in items for o in i.options}) or ["none"]}},
                        "text": {"type": "string"}}}},
            }}}},
    }


def _with_lessons(item, lessons: dict | None) -> dict:
    """Item brief + what planners taught about this item (lessons.py). No lessons -> identical brief (cache-stable)."""
    b = item.brief()
    taught = (lessons if lessons is not None else load_lessons()).get(item.id, [])
    if taught:
        b["planner_lessons"] = [t["lesson"] for t in taught]
    return b


def load_lessons() -> dict:
    from ..lessons import load
    return load()


def answers_for_block(cl: Checklist, block: int, segments: list, roles: dict, items: list | None = None,
                      lessons: dict | None = None) -> list:
    items = items if items is not None else [i for i in cl.block_items(block) if i.type in ("Radio", "Checkbox", "Freetext")]
    if not items:
        return []
    system = ANSWER_SYSTEM.replace("{roles}", json.dumps(roles.get("speakers", []))) \
                          .replace("{scope}", json.dumps(roles.get("out_of_scope", [])))
    user = ("CHECKLIST SECTION: " + cl.blocks[block] + "\n" + json.dumps([_with_lessons(i, lessons) for i in items], ensure_ascii=False)
            + "\n\nTRANSCRIPT\n" + render(segments))
    with llm.span(f"S4 answers: {cl.blocks[block]} #{block}", input={"items": len(items)}) as s:
        out = llm.json_call("transcript-answers", system, user, answers_schema(items), max_tokens=12000)
        s.update(output={"answers": len(out["answers"]),
                         "status": {a["item_id"][:8]: a["status"] for a in out["answers"]}})
    return out["answers"]


def chunks(cl: Checklist, size: int) -> list:
    """(block, items) work units of at most `size` items, split on segment borders where possible: more parallel
    calls = shorter wall time (output tokens dominate latency); each call still reads the whole transcript."""
    out = []
    for b in sorted({i.block for i in cl.items}):
        items = [i for i in cl.block_items(b) if i.type in ("Radio", "Checkbox", "Freetext")]
        cur = []
        for i in items:
            if cur and len(cur) >= size and i.segment != cur[-1].segment or len(cur) >= size * 2:
                out.append((b, cur))
                cur = []
            cur.append(i)
        if cur:
            out.append((b, cur))
    return out


def extract_v3(cl: Checklist, segments: list, chunk: int | None = None, roles_model: str | None = None) -> dict:
    """v3/v4: roles, then answers + history per chunk of items, all chunks in parallel.
    chunk=None -> ANSWER_CHUNK (default 4, measured fastest at equal accuracy); a large chunk = one call per block (v3)."""
    roles = roles_and_scope(segments, roles_model)
    work = chunks(cl, chunk or int(os.getenv("ANSWER_CHUNK", "4")))
    parts = llm.parallel(lambda w: answers_for_block(cl, w[0], segments, roles, w[1]), work, workers=12)
    return {"roles": roles, "answers": [a for p in parts for a in p]}
