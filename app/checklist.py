"""Step 1 · Compile any Reonic checklist into the fields the pipeline fills.

Nothing here knows a specific checklist: blocks, segments, items, options, slots and show/hide conditions are
all read from the checklist JSON at runtime (format: checklist.types.ts).
"""

import json

FILLABLE = ("Radio", "Checkbox", "Freetext", "Image")
CHOICE = ("Radio", "Checkbox")


def compile_checklist(cl: dict) -> dict:
    """Flatten the tree into ordered fields. Fillable fields get a short alias (F01), options a number and
    photo slots an alias (S01): models copy short labels reliably, UUIDs not."""
    fields, n_field, n_slot = [], 0, 0
    for bi, block in enumerate(cl.get("blocks", [])):
        for si, seg in enumerate(block.get("segments", [])):
            for item in seg.get("items", []):
                kind = item.get("type", "")
                f = {"id": item["id"], "type": kind, "title": item.get("title", ""),
                     "description": item.get("description", ""), "block": block.get("name", ""),
                     "segment": seg.get("name", ""), "group": f"{bi}.{si}", "fillable": kind in FILLABLE,
                     "required": bool(item.get("required")),
                     "conditions": [c for c in (block.get("conditionalAction"), seg.get("conditionalAction"),
                                                item.get("conditionalAction")) if c]}
                if f["fillable"]:
                    n_field += 1
                    f["alias"] = f"F{n_field:02d}"
                if kind in CHOICE:
                    f["options"] = [{"id": p["id"], "text": p.get("text", ""), "key": str(i + 1),
                                     "required": bool(p.get("required"))}
                                    for i, p in enumerate(item.get("parts", []))]
                    if kind == "Checkbox":
                        f["required"] = any(o["required"] for o in f["options"])
                if kind == "Image":
                    f["slots"] = []
                    for p in item.get("parts", []):
                        n_slot += 1
                        f["slots"].append({"id": p["id"], "alias": f"S{n_slot:02d}", "title": p.get("title", ""),
                                           "description": p.get("description", ""),
                                           "required": bool(p.get("required")),
                                           "max": int(p.get("maxAttachments", 10)),
                                           "allowed": p.get("allowedAttachmentType", "Image")})
                    f["required"] = any(s["required"] for s in f["slots"])
                if kind == "Signature":
                    f["signer"] = item.get("signingPersonType", "")
                fields.append(f)
    return {"type": cl.get("type"), "name": cl.get("name"), "fields": fields,
            "by_id": {f["id"]: f for f in fields},
            "by_alias": {f["alias"]: f for f in fields if f["fillable"]},
            "slots": {s["alias"]: (f, s) for f in fields for s in f.get("slots", [])}}


def groups(compiled: dict, kinds=("Radio", "Checkbox", "Freetext")) -> list[list[dict]]:
    """Fields of the given kinds, grouped by checklist segment, in display order."""
    out: dict[str, list] = {}
    for f in compiled["fields"]:
        if f["type"] in kinds:
            out.setdefault(f["group"], []).append(f)
    return list(out.values())


def describe(f: dict) -> str:
    """One field as the model sees it."""
    head = f'{f["alias"]} [{f["type"]}{", required" if f["required"] else ""}] {f["block"]} / {f["segment"]} / "{f["title"]}"'
    if f["description"]:
        head += f' — {" ".join(f["description"].split())[:300]}'
    if f["type"] in CHOICE:
        head += "\n    options: " + " | ".join(json.dumps(o["text"], ensure_ascii=False) for o in f["options"])
    return head


def describe_slot(f: dict, s: dict) -> str:
    text = f'{s["alias"]} {f["block"]} / {f["segment"]} / "{f["title"]}" → slot "{s["title"]}"'
    hint = " ".join(f'{f["description"]} {s["description"]}'.split())
    return text + (f" — {hint[:300]}" if hint else "")


# ------------------------------------------------------------------ values
def _option(f: dict, token) -> str | None:
    """Accept an option id, its number, or its text."""
    raw = str(token).strip().lower()
    flat = "".join(c for c in raw if c.isalnum())
    for o in f.get("options", []):  # exact id or text first; then the text without punctuation; then the option number
        if raw in (o["id"].lower(), o["text"].strip().lower()):
            return o["id"]
    for o in f.get("options", []):
        if flat and flat == "".join(c for c in o["text"].lower() if c.isalnum()):
            return o["id"]
    for o in f.get("options", []):
        if raw.rstrip(")").strip() == o["key"]:
            return o["id"]
    return None


def clean_value(f: dict, value):
    """Coerce a proposed value to what the field can hold, or None. Unknown options are dropped, never guessed."""
    kind = f["type"]
    if value in (None, "", [], {}):
        return None
    if kind == "Radio":
        if isinstance(value, list):
            value = value[0] if len(value) == 1 else None
        return _option(f, value) if value is not None else None
    if kind == "Checkbox":
        picked = {_option(f, v) for v in (value if isinstance(value, list) else [value])}
        return [o["id"] for o in f["options"] if o["id"] in picked] or None
    if kind == "Freetext":
        text = value if isinstance(value, str) else ", ".join(map(str, value)) if isinstance(value, list) else str(value)
        return text.strip() or None
    if kind == "Image":
        if not isinstance(value, dict):
            return None
        ok = {s["id"]: s["max"] for s in f["slots"]}
        out = {sid: list(dict.fromkeys(pids))[:ok[sid]] for sid, pids in value.items() if sid in ok and pids}
        return out or None
    return None


def display(f: dict, value) -> str:
    """Human-readable value."""
    if value in (None, "", [], {}):
        return ""
    names = {o["id"]: o["text"] for o in f.get("options", [])}
    if f["type"] == "Radio":
        return names.get(value, "")
    if f["type"] == "Checkbox":
        return ", ".join(names.get(v, "") for v in value)
    if f["type"] == "Image":
        return f'{sum(len(v) for v in value.values())} photo(s)'
    return str(value)


def same(f: dict, a, b) -> bool:
    if f["type"] == "Checkbox":
        return set(a or []) == set(b or [])
    if f["type"] == "Freetext":
        return " ".join(str(a or "").lower().split()) == " ".join(str(b or "").lower().split())
    return a == b


# ------------------------------------------------------------------ show / hide
def _part_filled(compiled: dict, items: dict, hidden: set, item_id: str, part_id: str) -> bool:
    f = compiled["by_id"].get(item_id)
    if not f or item_id in hidden:  # the parts of a hidden item count as not filled
        return False
    v = (items.get(item_id) or {}).get("value")
    if v in (None, "", [], {}):
        return False
    if f["type"] == "Radio":
        return v == part_id
    if f["type"] == "Checkbox":
        return part_id in v
    if f["type"] == "Image":
        return bool(v.get(part_id))
    return False


def hidden_fields(compiled: dict, items: dict) -> set:
    """Ids of fields hidden by a conditionalAction. Conditions only point at earlier items, so one pass in
    display order is enough."""
    hidden: set = set()
    for f in compiled["fields"]:
        for c in f["conditions"]:
            cond = c.get("condition", {})
            holds = _part_filled(compiled, items, hidden, cond.get("itemId"), cond.get("partId")) == bool(cond.get("filled"))
            if (c.get("action") == "show") != holds:  # show: hidden unless it holds; hide: hidden while it holds
                hidden.add(f["id"])
                break
    return hidden
