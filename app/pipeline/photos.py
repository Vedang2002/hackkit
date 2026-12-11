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
        out = llm.json_call("photo-sort", SORT_SYSTEM, user, sort_schema(cl), model=model or config.MODEL_FAST,
                            max_tokens=800)
        out["metrics"] = metrics(path)
        s.update(output=out)
    out["file"] = path.name
    return out
