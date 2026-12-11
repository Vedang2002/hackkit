"""Convert the hand-written answer keys (data/lab/answer_keys/transcript-N.md) into JSON the scorer uses.

    python scripts/answer_keys.py            -> writes data/lab/answer_keys/transcript-N.json, prints a summary

Rows of the "ANSWER KEY TABLE" are matched to checklist items by id (or its 8-char prefix). For Radio/Checkbox the
expected option ids are taken from backticked ids in the value cell, else from option texts that appear in it.
Edit the JSON by hand afterwards if a row was parsed wrong; the scorer only reads the JSON.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config  # noqa: E402
from app.checklist import default_checklist  # noqa: E402

KEYS = config.DATA_DIR / "lab" / "answer_keys"
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def norm_status(cell: str) -> str:
    c = cell.lower()
    if "n/a" in c or "not applicable" in c:
        return "na"
    for s in ("needs_human", "needs human", "conflict", "missing", "filled"):
        if s in c:
            return s.replace(" ", "_")
    return "unknown"


def options_in(cell: str, item) -> list[str]:
    ids = [u for u in UUID.findall(cell) if any(o["id"] == u for o in item.options)]
    if ids:
        return ids
    text = cell.lower()
    if text.strip() in ("", "(empty)") or text.startswith("(empty") or text.startswith("(none"):
        return []
    hits = []
    for o in sorted(item.options, key=lambda o: -len(o["text"])):  # longest first: "Frankfurt pan tile" before "Pantile"
        t = o["text"].lower()
        m = re.search(r"(?<![a-z])" + re.escape(t) + r"(?![a-z])", text)
        if m and not any(t in h[1] for h in hits):
            hits.append((m.start(), t, o["id"]))
    if item.type == "Radio":
        hits = sorted(hits)[:1]   # first mentioned wins
    return [h[2] for h in hits]


def parse(md: str, cl) -> dict:
    out = {}
    section = md.split("ANSWER KEY TABLE", 1)[-1].split("## 4.", 1)[0]
    for line in section.splitlines():
        if not line.startswith("|") or line.startswith("|---"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 4:
            continue
        key = cells[0].strip("` ")
        item = cl.by_id.get(key) or next((i for i in cl.items if key and i.id.startswith(key[:8]) and re.fullmatch(r"[0-9a-f]{8}.*", key)), None)
        if not item:
            continue
        image_table = item.type == "Image" and len(cells) == 6
        value, status = (cells[2], cells[3])
        seg_cell = cells[4] if len(cells) > 4 else ""
        conf = "" if image_table else (cells[5].lower() if len(cells) > 5 else "")
        note = cells[-1]
        e = {"title": item.title, "type": item.type, "status": norm_status(status), "value_text": value,
             "segments": [int(n) for n in re.findall(r"\d+", seg_cell)][:20], "confidence": conf, "note": note}
        if item.type in ("Radio", "Checkbox"):
            e["parts"] = options_in(value, item)
        if item.id in out:   # same id listed twice (rare): keep the first, note it
            out[item.id].setdefault("duplicates", []).append(e)
        else:
            out[item.id] = e
    return out


def main():
    cl = default_checklist()
    for md_path in sorted(KEYS.glob("transcript-*.md")):
        key = parse(md_path.read_text(encoding="utf-8"), cl)
        (KEYS / (md_path.stem + ".json")).write_text(json.dumps({"transcript": md_path.stem, "items": key},
                                                                indent=1, ensure_ascii=False), encoding="utf-8")
        from collections import Counter
        st = Counter(v["status"] for v in key.values())
        no_part = [v["title"] for v in key.values() if v["type"] == "Radio" and v["status"] == "filled" and not v.get("parts")]
        missing_rows = [i.title for i in cl.items if i.id not in key]
        print(f"{md_path.stem}: {len(key)}/{len(cl.items)} items, {dict(st)}")
        if no_part:
            print("   filled Radio without a parsed option:", no_part)
        if missing_rows:
            print("   items without a row:", missing_rows)


if __name__ == "__main__":
    main()
