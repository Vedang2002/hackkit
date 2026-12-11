"""Any Reonic checklist JSON -> a flat list of fillable items keyed by id, and back to Reonic's format.

Nothing here knows about a specific checklist: blocks, items, options and photo slots are all read from the JSON.
Titles repeat (two "Step 1 - Grid operator registration" blocks, many "Signature" items), so ids are the only key.
"""
import json
from dataclasses import dataclass, field
from pathlib import Path

FILLABLE = {"Radio", "Checkbox", "Freetext", "Image"}
DISPLAY_ONLY = {"Title", "Description", "PlannedLayout", "Datasheets", "ComponentList", "CircuitPlan"}


@dataclass
class Item:
    id: str
    type: str                     # Radio | Checkbox | Freetext | Image | Signature
    title: str
    description: str
    block: int                    # index of the block
    block_name: str
    segment: str
    path: str                     # "PV > PV: Roof planning > Tile type": unique, human-readable
    required: bool = False
    options: list = field(default_factory=list)   # Radio/Checkbox: [{id, text}]; Image: [{id, title, description, required, max}]
    condition: dict | None = None  # conditionalAction of the item, its segment or its block
    hint: str = ""                # Description items just before it (context for the model, not filled)

    def option_text(self, part_id: str) -> str:
        return next((o.get("text") or o.get("title") for o in self.options if o["id"] == part_id), "")

    def brief(self) -> dict:
        """What a model needs to know about the item."""
        d = {"id": self.id, "type": self.type, "where": self.path, "question": self.title}
        if self.description:
            d["help"] = self.description[:300]
        if self.hint:
            d["hint"] = self.hint[:300]
        if self.type in ("Radio", "Checkbox"):
            d["options"] = [{"id": o["id"], "text": o["text"]} for o in self.options]
        if self.type == "Image":
            d["slots"] = [{"id": o["id"], "what": o["title"], "help": o["description"][:200]} for o in self.options]
        return d


class Checklist:
    def __init__(self, raw: dict, source: str = ""):
        self.raw = raw
        self.source = source
        self.name = raw.get("name") or Path(source).stem
        self.type = raw.get("type", "")
        self.items: list[Item] = []
        self.signatures: list[Item] = []
        for bi, b in enumerate(raw["blocks"]):
            for s in b["segments"]:
                hint = ""
                for it in s["items"]:
                    t = it["type"]
                    if t == "Description":
                        hint = f"{it.get('title', '')}: {it.get('description', '')}"
                        continue
                    if t in DISPLAY_ONLY:
                        continue
                    item = Item(
                        id=it["id"], type=t, title=it.get("title", ""), description=it.get("description", ""),
                        block=bi, block_name=b["name"], segment=s["name"],
                        path=f"{b['name']} > {s['name']} > {it.get('title', '')}",
                        required=bool(it.get("required")),
                        condition=it.get("conditionalAction") or s.get("conditionalAction") or b.get("conditionalAction"),
                        hint=hint,
                    )
                    if t in ("Radio", "Checkbox"):
                        item.options = [{"id": p["id"], "text": p["text"], "required": p.get("required", False)}
                                        for p in it.get("parts", [])]
                        if t == "Checkbox":
                            item.required = any(p.get("required") for p in it.get("parts", []))
                    elif t == "Image":
                        item.options = [{"id": p["id"], "title": p.get("title", ""), "description": p.get("description", ""),
                                         "required": p.get("required", False), "max": p.get("maxAttachments", 1),
                                         "accepts": p.get("allowedAttachmentType", "Image")} for p in it.get("parts", [])]
                        item.required = any(p.get("required") for p in it.get("parts", []))
                    if t == "Signature":
                        self.signatures.append(item)   # never filled: a person signs
                    elif t in FILLABLE:
                        self.items.append(item)
        self.by_id = {i.id: i for i in self.items}
        self.blocks = [b["name"] for b in raw["blocks"]]

    @classmethod
    def load(cls, path: str | Path) -> "Checklist":
        p = Path(path)
        return cls(json.loads(p.read_text(encoding="utf-8")), str(p))

    def block_items(self, block: int, types: set | None = None) -> list[Item]:
        return [i for i in self.items if i.block == block and (types is None or i.type in types)]

    def slots(self) -> list[dict]:
        """Every photo upload slot in the checklist, with its item."""
        return [{"slot_id": o["id"], "item_id": i.id, "what": o["title"], "help": o["description"],
                 "where": i.path, "required": o["required"], "max": o["max"]}
                for i in self.items if i.type == "Image" for o in i.options]

    def visible(self, item: Item, answers: dict) -> bool:
        """Evaluate conditionalAction against current answers ({item_id: {"parts": [part ids]}})."""
        c = item.condition
        if not c:
            return True
        cond = c.get("condition", {})
        filled = cond.get("partId") in (answers.get(cond.get("itemId"), {}).get("parts") or [])
        holds = filled == cond.get("filled", True)
        return holds if c.get("action") == "show" else not holds

    def to_reonic(self, state: dict) -> dict:
        """Filled copy of the original JSON. state: {item_id: {"parts": [...], "text": str, "files": {slot_id: [...]}}}.
        Signatures stay empty. Values are added as `answer` on items so the template itself is unchanged."""
        out = json.loads(json.dumps(self.raw))
        for b in out["blocks"]:
            for s in b["segments"]:
                for it in s["items"]:
                    st = state.get(it["id"])
                    if not st or it["type"] == "Signature":
                        continue
                    if it["type"] in ("Radio", "Checkbox"):
                        it["answer"] = {"selectedPartIds": st.get("parts", [])}
                    elif it["type"] == "Freetext":
                        it["answer"] = {"text": st.get("text", "")}
                    elif it["type"] == "Image":
                        it["answer"] = {"attachments": st.get("files", {})}
        return out


def default_checklist() -> Checklist:
    from . import config
    paths = sorted((config.DATA_DIR / "checklist" / "examples").glob("*.json"))
    if not paths:
        raise FileNotFoundError("No checklist JSON in data/checklist/examples/")
    return Checklist.load(paths[0])
