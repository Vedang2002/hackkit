"""Photo steps. S1: sort + quality (which upload slot, is the photo usable). S2: facts read off the photo.

Quality has two parts: Pillow metrics in Python (blur, brightness, glare) and what the model sees
(finger in frame, cover closed, nameplate unreadable). Slots come from the checklist JSON, never hardcoded.
"""
import json
from pathlib import Path

from PIL import Image, ImageFilter, ImageStat

from .. import llm
from ..checklist import Checklist


# ---------------------------------------------------------------- Python quality metrics
def metrics(path: Path) -> dict:
    """Blur (variance of edges), brightness and share of blown-out pixels, on a 512 px copy."""
    im = Image.open(path).convert("L")
    im.thumbnail((512, 512))
    edges = im.filter(ImageFilter.FIND_EDGES)
    sharp = ImageStat.Stat(edges).var[0]
    bright = ImageStat.Stat(im).mean[0]
    hist = im.histogram()
    blown = sum(hist[250:]) / max(1, sum(hist))
    return {"sharpness": round(sharp, 1), "brightness": round(bright, 1), "blown_out": round(blown, 3),
            "w": Image.open(path).size[0], "h": Image.open(path).size[1]}


# ---------------------------------------------------------------- S1 sort + quality
SORT_SYSTEM = """You sort a photo from a home site visit (solar / battery / heat pump) into the installer's checklist
upload slots, and judge if it is usable. Slots are listed with id, what to upload and where in the checklist.
- slot_ids: the slot(s) this photo belongs in, best first. Empty if it fits none.
- category: a short label of what the photo shows (e.g. "meter cabinet, door open", "roof tiles close-up").
- issues: quality problems that matter for a planner: blurry, too_dark, glare, finger_in_frame, cover_closed,
  label_unreadable, partial_view, wrong_subject. Empty if fine.
- usable: false only if a planner could not use it for its slot.
- seen: one sentence of what is actually visible that matters for the checklist (no guessing)."""

ISSUES = ["blurry", "too_dark", "glare", "finger_in_frame", "cover_closed", "label_unreadable", "partial_view",
          "wrong_subject"]


def sort_schema(cl: Checklist) -> dict:
    return {"type": "object", "additionalProperties": False,
            "required": ["slot_ids", "category", "issues", "usable", "seen"],
            "properties": {
                "slot_ids": {"type": "array", "items": {"type": "string", "enum": [s["slot_id"] for s in cl.slots()]}},
                "category": {"type": "string"},
                "issues": {"type": "array", "items": {"type": "string", "enum": ISSUES}},
                "usable": {"type": "boolean"},
                "seen": {"type": "string"}}}


def sort_photo(cl: Checklist, path: Path, model: str | None = None) -> dict:
    from .. import config
    slots = [{"id": s["slot_id"], "what": s["what"], "help": s["help"][:160], "where": s["where"]} for s in cl.slots()]
    user = [{"type": "text", "text": "SLOTS\n" + json.dumps(slots, ensure_ascii=False)}, llm.image_part(path, "low")]
    with llm.span(f"S1 sort: {path.name}", input={"photo": path.name}) as s:
        out = llm.json_call("photo-sort", SORT_SYSTEM, user, sort_schema(cl), model=model or config.MODEL,
                            max_tokens=800)
        out["metrics"] = metrics(path)
        s.update(output=out)
    out["file"] = path.name
    return out


# ---------------------------------------------------------------- S2 facts read off the photo
FACTS_SYSTEM = """You look at one photo from a home site visit (solar / battery / heat pump) and report only what is
VISIBLE. The photo was sorted into: {slots}. Below are the checklist items this photo could answer.
- facts: one per item the photo actually answers. part_ids for Radio/Checkbox options, text for Freetext
  (exact numbers/labels as printed). visible=true only if you can really see it. Never answer with an option that
  means unsure / unknown: use visible=false instead. If something that matters is
  hidden (cover closed, label unreadable, cut off), add a fact with visible=false and say what is hidden in what_i_see.
- observations: things an experienced installer would flag for the planner even if no item asks for them:
  e.g. old meter cabinet (wooden board, screw-in fuses, no free meter space), corrugated fibre-cement roof sheets
  (possible asbestos), closed cover hiding the main fuse, damage, moisture, tight access, obstacles on the roof
  (chimney, skylight, dormer, dish), existing PV / solar thermal / wallbox. severity: high (cost or safety risk,
  can block installation), medium (affects planning), low (good to know). Empty if nothing.
  fix_on_site: true only if something the planner NEEDS (a checklist item above, the main fuse and its rating, the
  meter number or reading, free space in the meter cabinet, the roof material) is hidden or unreadable here AND the
  consultant can fix it right now (open an unsealed cover, avoid the glare, step back, photograph the label up close).
  action is that instruction in a few words (e.g. "Remove the cover and photograph the main fuse"). If the cover is
  sealed by the grid operator, fix_on_site stays false and you say so in text. Not for general measurements or
  extra photos of other areas. Otherwise false and action "". retake_slot: the upload slot the photo from that action
  belongs in (from SLOTS), or "none".
  A cover or door the consultant opened for this photo is not a hazard; don't flag it.
Never guess beyond the pixels."""


def facts_schema(items, slots: list | None = None) -> dict:
    parts = sorted({o["id"] for i in items for o in i.options}) or ["none"]
    slot_ids = ["none"] + [x["slot_id"] for x in (slots or [])]
    return {"type": "object", "additionalProperties": False, "required": ["facts", "observations"],
            "properties": {
                "facts": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["item_id", "part_ids", "text", "visible", "what_i_see"],
                    "properties": {"item_id": {"type": "string", "enum": [i.id for i in items] or ["none"]},
                                   "part_ids": {"type": "array", "items": {"type": "string", "enum": parts}},
                                   "text": {"type": "string"}, "visible": {"type": "boolean"},
                                   "what_i_see": {"type": "string"}}}},
                "observations": {"type": "array", "items": {
                    "type": "object", "additionalProperties": False,
                    "required": ["severity", "text", "fix_on_site", "action", "retake_slot"],
                    "properties": {"severity": {"type": "string", "enum": ["high", "medium", "low"]},
                                   "text": {"type": "string"}, "fix_on_site": {"type": "boolean"},
                                   "action": {"type": "string"},
                                   "retake_slot": {"type": "string", "enum": slot_ids}}}}}}


def items_for_slots(cl: Checklist, slot_ids: list) -> list:
    """The questions a photo in these slots can answer: the choice/text items of the same segment(s), else block(s)."""
    slot_items = {s["item_id"] for s in cl.slots() if s["slot_id"] in slot_ids}
    segs = {(cl.by_id[i].block, cl.by_id[i].segment) for i in slot_items}
    items = [i for i in cl.items if (i.block, i.segment) in segs and i.type in ("Radio", "Checkbox", "Freetext")]
    if not items:
        blocks = {b for b, _ in segs}
        items = [i for i in cl.items if i.block in blocks and i.type in ("Radio", "Checkbox", "Freetext")]
    return items


def photo_facts(cl: Checklist, path: Path, sorted_: dict) -> dict:
    items = items_for_slots(cl, sorted_["slot_ids"])
    slot_names = [s["what"] for s in cl.slots() if s["slot_id"] in sorted_["slot_ids"]] or ["no slot"]
    system = FACTS_SYSTEM.replace("{slots}", ", ".join(slot_names))
    slots = cl.slots()
    user = [{"type": "text", "text": "ITEMS\n" + json.dumps([i.brief() for i in items], ensure_ascii=False) +
             "\n\nSLOTS\n" + json.dumps([{"id": x["slot_id"], "what": x["what"]} for x in slots], ensure_ascii=False)},
            llm.image_part(path, "high")]
    with llm.span(f"S2 facts: {path.name}", input={"photo": path.name, "slots": slot_names, "items": len(items)}) as s:
        out = llm.json_call("photo-facts", system, user, facts_schema(items, slots), max_tokens=3000)
        s.update(output=out)
    valid = {i.id for i in items}
    out["facts"] = [f for f in out["facts"] if f["item_id"] in valid]
    out["file"] = path.name
    return out


def process(cl: Checklist, paths: list) -> list:
    """S1 for all photos, then S2 for the usable ones. Parallel, keeps Langfuse nesting."""
    sorted_all = llm.parallel(lambda p: sort_photo(cl, p), paths, workers=8)
    by_name = {p.name: p for p in paths}

    def facts(s):
        if not s["slot_ids"] and "wrong_subject" in s["issues"]:
            return {**s, "facts": [], "observations": []}
        return {**s, **photo_facts(cl, by_name[s["file"]], s)}
    return llm.parallel(facts, sorted_all, workers=8)
