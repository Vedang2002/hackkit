"""S5 grounding gate + S6 reconcile. Pure Python: no model calls.

Every claim must quote the segment it cites (fuzzy match) and use real item/option ids, else it is dropped and logged.
Then per item: rank claims by HOW they are known, then by time; detect real conflicts; keep the belief history.
"""
import re
from difflib import SequenceMatcher

from ..checklist import Checklist

# How much a claim counts. Photo evidence is added later with its own weight.
WEIGHT = {"photo": 6, "measured": 5, "corrected": 5, "stated": 4, "wish": 3, "guess": 2, "hearsay": 1,
          "suggestion": 0, "other_property": -1, "other_person": -1, "small_talk": -1}
KIND_LABEL = {"photo": "seen on photo", "measured": "measured", "corrected": "corrected", "stated": "stated",
              "wish": "customer wish", "guess": "guess", "hearsay": "hearsay", "suggestion": "consultant suggestion",
              "other_property": "another property", "other_person": "another person", "small_talk": "small talk"}
FILL_AT = 3          # a claim needs at least this weight to fill a field
CONFLICT_AT = 4      # two disagreeing claims at or above this weight (and the later one isn't a correction) = Conflict


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", " ", s.lower()).split().__str__()


def quote_matches(quote: str, text: str) -> float:
    q = " ".join(re.sub(r"[^a-z0-9 ]", " ", quote.lower()).split())
    t = " ".join(re.sub(r"[^a-z0-9 ]", " ", text.lower()).split())
    if not q:
        return 0.0
    if q in t:
        return 1.0
    sm = SequenceMatcher(None, q, t)
    return sum(b.size for b in sm.get_matching_blocks()) / len(q)


def ground(claims: list, segments: list, cl: Checklist, scope: list | None = None) -> tuple[list, list]:
    """S5. Returns (kept, dropped). Also applies the out-of-scope passages from S3."""
    kept, dropped = [], []
    out_ranges = [(o["from_segment"], o["to_segment"], o["kind"]) for o in (scope or [])]
    for c in claims:
        item = cl.by_id.get(c["item_id"])
        reason = None
        if not item:
            reason = "unknown item id"
        elif any(p not in {o["id"] for o in item.options} for p in c.get("part_ids", [])):
            reason = "option does not belong to this item"
        elif c.get("source") == "transcript":
            segs = [i for i in c.get("segment_ids", []) if 0 <= i < len(segments)]
            if not segs:
                reason = "no valid segment cited"
            else:
                best = max(quote_matches(c.get("quote", ""), segments[i]["text"]) for i in segs)
                c["grounding"] = round(best, 2)
                if best < 0.6:
                    reason = f"quote not found in cited segment ({best:.2f})"
                c["time"] = segments[min(segs)]["timeSeconds"]
                c["speaker"] = segments[min(segs)]["speaker"]
                for a, b, kind in out_ranges:
                    if any(a <= i <= b for i in segs) and kind != "small_talk" and c["kind"] in ("stated", "guess", "measured"):
                        c["scope_note"] = f"in a passage flagged as {kind}"
        if reason:
            dropped.append({**c, "dropped": reason})
        else:
            kept.append(c)
    return kept, dropped


def weight(c: dict) -> int:
    w = WEIGHT.get(c["kind"], 0)
    if not c.get("about_this_house", True):
        w = -1
    return w


def reconcile(cl: Checklist, claims: list, locked: dict | None = None) -> dict:
    """S6. claims: grounded transcript claims + photo claims. locked: human answers {item_id: {...}}.
    Returns {item_id: state}. state = value (parts/text/files), status, confidence, evidence, history, note."""
    locked = locked or {}
    by_item: dict[str, list] = {}
    for c in claims:
        by_item.setdefault(c["item_id"], []).append(c)
    out = {}
    for item in cl.items:
        cs = sorted(by_item.get(item.id, []), key=lambda c: (c.get("time", 1e9), c.get("segment_ids", [0])[:1]))
        history = [{"time": c.get("time"), "kind": c["kind"], "label": KIND_LABEL.get(c["kind"], c["kind"]),
                    "weight": weight(c), "parts": c.get("part_ids", []), "text": c.get("text", ""),
                    "quote": c.get("quote", ""), "segments": c.get("segment_ids", []), "speaker": c.get("speaker"),
                    "role": c.get("speaker_role"), "source": c.get("source"), "file": c.get("file")} for c in cs]
        if item.id in locked:
            out[item.id] = {**locked[item.id], "status": "filled", "confidence": 1.0, "locked": True,
                            "history": history, "evidence": [{"type": "human", "note": locked[item.id].get("note", "")}]}
            continue
        usable = [c for c in cs if weight(c) >= FILL_AT]
        if item.type in ("Radio", "Checkbox"):      # a choice needs a chosen option; text-only claims are context
            usable = [c for c in usable if c.get("part_ids")]
            cs_choice = [c for c in cs if c.get("part_ids")]
        else:
            cs_choice = cs
        st = {"parts": [], "text": "", "files": {}, "status": "missing", "confidence": 0.0, "evidence": [],
              "history": history, "note": "", "locked": False}
        if item.type == "Image":
            for c in cs:
                if c.get("source") == "photo":
                    for p in c.get("part_ids", []):
                        st["files"].setdefault(p, []).append(c["file"])
            mentioned = [c for c in cs if c.get("source") == "transcript"]
            req_empty = [o["title"] for o in item.options if o["required"] and not st["files"].get(o["id"])]
            if st["files"]:
                st["status"], st["confidence"] = ("missing" if req_empty else "filled"), 0.8
                st["evidence"] = [{"type": "photo", "file": f} for fs in st["files"].values() for f in fs]
            if req_empty:
                st["note"] = "No photo for: " + ", ".join(req_empty) + (
                    " (the consultant said he took it)" if mentioned else "")
            out[item.id] = st
            continue
        if not usable:
            weak = [c for c in cs_choice if 0 < weight(c) < FILL_AT]
            if weak:  # only a guess or hearsay: a human should confirm
                best = weak[-1]
                st.update(status="needs_human", confidence=0.3, parts=best.get("part_ids", []), text=best.get("text", ""),
                          note=f"Only a {KIND_LABEL[best['kind']]}: \"{best.get('quote', '')}\"",
                          evidence=[_ev(best)])
            elif cs:
                st["note"] = "Mentioned only as " + ", ".join(sorted({KIND_LABEL.get(c['kind'], c['kind']) for c in cs}))
            out[item.id] = st
            continue
        top_w = max(weight(c) for c in usable)
        best = [c for c in usable if weight(c) == top_w][-1]        # strongest kind, latest wins
        if item.type == "Checkbox":
            parts = []
            for c in usable:                                         # union of everything stated about this house
                for p in c.get("part_ids", []):
                    if p not in parts:
                        parts.append(p)
            st["parts"] = parts
        elif item.type == "Radio":
            st["parts"] = best.get("part_ids", [])[:1]
        else:
            texts = []
            for c in usable:
                if weight(c) >= top_w - 1 and c.get("text") and c["text"] not in texts:
                    texts.append(c["text"])
            st["text"] = "; ".join(texts[-3:])
        st["evidence"] = [_ev(c) for c in usable if weight(c) >= top_w - 1][-3:]
        st["status"] = "filled"
        agree = sum(1 for c in usable if set(c.get("part_ids", [])) == set(best.get("part_ids", [])))
        st["confidence"] = round(min(0.98, 0.45 + 0.08 * top_w + 0.05 * (agree - 1)), 2)
        if item.type == "Radio":
            strong = [c for c in usable if weight(c) >= CONFLICT_AT and c.get("part_ids")]
            values = {tuple(c["part_ids"][:1]) for c in strong}
            if len(values) > 1:
                last = strong[-1]
                photo = [c for c in strong if c["kind"] == "photo"]
                talk = [c for c in strong if c["kind"] != "photo"]
                if photo and talk and {tuple(c["part_ids"][:1]) for c in photo} != {tuple(c["part_ids"][:1]) for c in talk}:
                    st["status"] = "conflict"
                    st["note"] = "Photo and conversation disagree."
                elif last["kind"] != "corrected" and len(set(tuple(c["part_ids"][:1]) for c in strong[-2:])) > 1:
                    st["status"] = "conflict"
                    st["note"] = "Two statements disagree and neither corrects the other."
            changed = [h for h in history if h["weight"] > 0 and h["parts"] and h["parts"][:1] != st["parts"]]
            if changed and st["status"] == "filled":
                h = changed[-1]
                st["note"] = f"Changed from \"{', '.join(cl.by_id[item.id].option_text(p) for p in h['parts'])}\" ({h['label']})."
        if best["kind"] == "guess":
            st["note"] = (st["note"] + " Based on a guess.").strip()
        out[item.id] = st
    return out


def _ev(c: dict) -> dict:
    if c.get("source") == "photo":
        return {"type": "photo", "file": c.get("file"), "what": c.get("text", ""), "kind": c["kind"]}
    return {"type": "transcript", "segments": c.get("segment_ids", []), "quote": c.get("quote", ""),
            "time": c.get("time"), "speaker": c.get("speaker"), "role": c.get("speaker_role"), "kind": c["kind"]}


def verify_answers(cl: Checklist, answers: list, segments: list) -> tuple[dict, list]:
    """v3: the model proposes an answer + its history per item; Python checks it.
    - every history quote must match its cited segment, else that entry is dropped (logged)
    - a filled answer needs at least one grounded statement supporting it, else -> needs_human
    - support that is only about another house/person or only a consultant suggestion -> missing
    - confidence comes from the strongest grounded kind behind the chosen value
    Returns (state, dropped)."""
    state, dropped = {}, []
    for a in answers:
        item = cl.by_id.get(a["item_id"])
        if not item:
            dropped.append({**a, "dropped": "unknown item id"})
            continue
        valid = {o["id"] for o in item.options}
        parts = [p for p in a.get("part_ids", []) if p in valid]
        if item.type == "Radio":
            parts = parts[:1]
        hist = []
        for h in a.get("history", []):
            segs = [i for i in h.get("segment_ids", []) if 0 <= i < len(segments)]
            g = max((quote_matches(h.get("quote", ""), segments[i]["text"]) for i in segs), default=0.0)
            entry = {"time": segments[min(segs)]["timeSeconds"] if segs else None, "kind": h["kind"],
                     "label": KIND_LABEL.get(h["kind"], h["kind"]), "weight": WEIGHT.get(h["kind"], 0),
                     "parts": [p for p in h.get("part_ids", []) if p in valid], "text": h.get("text", ""),
                     "quote": h.get("quote", ""), "segments": segs, "role": h.get("speaker_role"),
                     "speaker": segments[min(segs)]["speaker"] if segs else None, "source": "transcript",
                     "grounding": round(g, 2)}
            if g < 0.6:
                dropped.append({"item_id": item.id, "title": item.title, "quote": h.get("quote", ""),
                                "dropped": f"quote not found in cited segment ({g:.2f})"})
                continue
            hist.append(entry)
        hist.sort(key=lambda h: h["time"] if h["time"] is not None else 1e9)
        st = {"parts": parts, "text": a.get("text", "") if item.type == "Freetext" else "", "files": {},
              "status": a["status"], "note": a.get("note", ""), "history": hist, "locked": False}
        support = [h for h in hist if (not parts or set(parts) & set(h["parts"]) or item.type == "Freetext")]
        answered = bool(parts or st["text"].strip())
        if st["status"] == "filled" and answered:
            if not support:
                st["status"], st["note"] = "needs_human", ("No supporting quote found. " + st["note"]).strip()
            elif all(h["weight"] <= 0 for h in support):
                kinds = ", ".join(sorted({h["label"] for h in support}))
                st.update(status="missing", parts=[], text="", note=f"Only mentioned as {kinds}.")
        if st["status"] == "filled" and not answered:
            st["status"] = "missing"
        best = max((h["weight"] for h in support if h["weight"] > 0), default=0)
        st["confidence"] = round(min(0.98, 0.4 + 0.1 * best), 2) if st["status"] == "filled" else (0.3 if st["status"] == "needs_human" else 0.0)
        if st["status"] == "filled" and best and best <= WEIGHT["guess"]:
            st["note"] = (st["note"] + " Based on a guess.").strip()
        st["evidence"] = [{"type": "transcript", "segments": h["segments"], "quote": h["quote"], "time": h["time"],
                           "speaker": h["speaker"], "role": h["role"], "kind": h["kind"]} for h in support[-3:]]
        state[item.id] = st
    return state, dropped


# ---------------------------------------------------------------- S6 merge photos into the conversation answers
BLOCKING = {"blurry", "too_dark", "finger_in_frame", "wrong_subject"}   # photo can't serve its slot
RETAKE = {"glare", "cover_closed", "label_unreadable"}  # usable, but hides something: retake before leaving


def _photo_rank(p: dict, slot_id: str) -> tuple:
    usable = p.get("usable", True) and not (set(p.get("issues", [])) & BLOCKING)
    return (usable, -p["slot_ids"].index(slot_id), not (set(p.get("issues", [])) & RETAKE),
            p.get("metrics", {}).get("sharpness", 0))


def _new_state(item) -> dict:
    return {"parts": [], "text": "", "files": {}, "status": "missing", "note": "", "history": [], "locked": False,
            "confidence": 0.0, "evidence": []}


def merge_photos(cl: Checklist, state: dict, photos: list) -> tuple[dict, list]:
    """Python decides how photo facts (S2) combine with the conversation answers (S5).
    - Image slots get the best photos sorted into them (up to max); empty required slot -> missing.
    - A photo that agrees with the conversation raises confidence; one that fills an empty item fills it.
    - Photo vs conversation disagree -> conflict, unless the conversation only guessed (photo wins, noted).
    - Photos that disagree with each other -> conflict.
    - Hidden things (visible=false) and high/medium observations become flags.
    Returns (state, flags)."""
    state = {k: {**v, "history": list(v.get("history", [])), "evidence": list(v.get("evidence", []))}
             for k, v in state.items()}
    flags = []

    # 1. image slots
    for item in (i for i in cl.items if i.type == "Image"):
        st = state.setdefault(item.id, _new_state(item))
        missing_req = []
        for o in item.options:
            cands = sorted((p for p in photos if o["id"] in p.get("slot_ids", [])),
                           key=lambda p: _photo_rank(p, o["id"]), reverse=True)
            good = [p for p in cands if _photo_rank(p, o["id"])[0]]
            chosen = good[: o.get("max") or 1]
            st["files"][o["id"]] = [p["file"] for p in chosen]
            for p in chosen:
                st["evidence"].append({"type": "photo", "file": p["file"], "slot": o["title"], "seen": p.get("seen", "")})
                bad = sorted(set(p.get("issues", [])) & RETAKE)
                newer = [q for q in photos[photos.index(p) + 1:] if o["id"] in q.get("slot_ids", [])]
                if bad and not newer and not any(f["kind"] == "retake" and f["file"] == p["file"] for f in flags):
                    flags.append({"severity": "medium", "kind": "retake", "item_id": item.id, "file": p["file"],
                                  "text": f"{o['title']}: photo has {', '.join(b.replace('_', ' ') for b in bad)}. Retake before leaving."})
            for p in cands:
                if p not in chosen and not _photo_rank(p, o["id"])[0] and \
                        not any(f["kind"] == "unusable_photo" and f["file"] == p["file"] for f in flags):
                    flags.append({"severity": "low", "kind": "unusable_photo", "item_id": item.id, "file": p["file"],
                                  "text": f"{o['title']}: photo not usable ({', '.join(p.get('issues', [])) or 'quality'})."})
            if o.get("required") and not chosen:
                missing_req.append(o["title"])
        n = sum(len(v) for v in st["files"].values())
        if missing_req:
            st.update(status="missing", note="No photo yet: " + "; ".join(missing_req))
        elif n:
            st.update(status="filled", confidence=0.9, note="")
        else:
            st.update(status="missing", note="No photo yet.")

    # 2. facts read off photos
    slots_of = {p["file"]: p.get("slot_ids", []) for p in photos}
    by_item: dict[str, list] = {}
    for p in photos:
        for f in p.get("facts", []):
            by_item.setdefault(f["item_id"], []).append({**f, "file": p["file"]})
    for item_id, facts in by_item.items():
        item = cl.by_id.get(item_id)
        if not item or item.type == "Image":
            continue
        st = state.setdefault(item_id, _new_state(item))
        valid = {o["id"] for o in item.options}
        seen = []
        for f in facts:
            parts = [x for x in f["part_ids"] if x in valid]
            if item.type == "Radio":
                parts = parts[:1]
            entry = {"time": None, "kind": "photo", "label": "seen on photo", "weight": 6, "parts": parts,
                     "text": f["text"] if item.type == "Freetext" else "", "quote": f["what_i_see"], "segments": [],
                     "role": None, "speaker": None, "source": "photo", "file": f["file"], "grounding": 1.0}
            if not f["visible"]:
                if st["status"] != "filled" and not any(x["kind"] == "hidden" and x["item_id"] == item_id for x in flags):
                    flags.append({"severity": "high" if item.required else "medium", "kind": "hidden", "item_id": item_id,
                                  "file": f["file"], "text": f"{item.title}: not visible on photo. {f['what_i_see']}"})
                continue
            if item.type in ("Radio", "Checkbox") and not parts:
                continue
            if item.type == "Freetext" and not entry["text"].strip():
                continue
            st["history"].append(entry)
            seen.append(entry)
        if not seen or st.get("locked"):
            continue
        if item.type == "Checkbox":   # several things can be true at once: photos add up
            pv = sorted({x for e in seen for x in e["parts"]})
            added = [x for x in pv if x not in st["parts"]]
            if added:
                st.update(parts=sorted(set(st["parts"]) | set(pv)), status="filled",
                          confidence=max(st.get("confidence", 0), 0.9),
                          note=(st["note"] + " Photo adds: " + ", ".join(item.option_text(x) for x in added) + ".").strip())
            st["evidence"] += [{"type": "photo", "file": e["file"], "seen": e["quote"]} for e in seen]
            continue
        photo_vals = {tuple(sorted(e["parts"])) for e in seen} if item.type != "Freetext" else set()
        if len(photo_vals) > 1:
            # prefer photos taken for this item's own upload slot (the tile close-up over a shed in the background)
            # the photo item nearest to this question in the checklist (same segment) is its own evidence slot
            pos = {i.id: n for n, i in enumerate(cl.items)}
            imgs = [i for i in cl.items if i.type == "Image" and (i.block, i.segment) == (item.block, item.segment)]
            near = min(imgs, key=lambda i: abs(pos[i.id] - pos[item.id]), default=None)
            own_slots = {o["id"] for o in near.options} if near else set()
            own = [e for e in seen if set(slots_of.get(e["file"], [])) & own_slots]
            own_vals = {tuple(sorted(e["parts"])) for e in own}
            if len(own_vals) == 1:
                others = photo_vals - own_vals
                names = ", ".join(", ".join(item.option_text(x) for x in v) for v in others)
                flags.append({"severity": "medium", "kind": "observation", "item_id": item_id, "file": None,
                              "text": f"{item.title}: other photos show {names}. A second building or roof?"})
                seen = own
                photo_vals = own_vals
        if len(photo_vals) > 1:
            names = " vs ".join(", ".join(item.option_text(x) for x in v) for v in photo_vals)
            files = ", ".join(sorted({e["file"][23:29] for e in seen}))
            st.update(status="conflict", confidence=0.3, note=f"Photos disagree: {names}. Same roof/object, or a second one?")
            flags.append({"severity": "high", "kind": "conflict", "item_id": item_id, "file": seen[-1]["file"],
                          "text": f"{item.title}: photos disagree ({names}). Check if a second building or roof is involved."})
            st["evidence"] += [{"type": "photo", "file": e["file"], "seen": e["quote"]} for e in seen]
            continue
        if item.type == "Freetext":
            if st["status"] != "filled" or not st["text"].strip():
                st.update(text=seen[0]["text"], status="filled", confidence=0.95, note="From photo.")
            st["evidence"] += [{"type": "photo", "file": e["file"], "seen": e["quote"]} for e in seen]
            continue
        pv = list(next(iter(photo_vals)))
        talk = [h for h in st["history"] if h.get("source") != "photo" and h["weight"] > 0 and h["parts"]]
        strongest = max((h["weight"] for h in talk), default=0)
        if st["status"] != "filled" or not st["parts"]:
            st.update(parts=pv, status="filled", confidence=0.95, note="From photo; not said in the conversation.")
        elif set(st["parts"]) == set(pv):
            st.update(confidence=0.98, note=(st["note"] + " Photo confirms.").strip())
        elif strongest <= WEIGHT["guess"] or not any(h.get("role") == "consultant" for h in talk if h["weight"] >= strongest):
            # the photo beats a guess, or a layperson's claim; a consultant's own statement/measurement still conflicts
            said = ", ".join(item.option_text(x) for x in st["parts"])
            who = "a guess" if strongest <= WEIGHT["guess"] else "the homeowner's statement"
            st.update(parts=pv, confidence=0.9, note=f"Photo overrides {who} in the conversation ({said}).")
            flags.append({"severity": "medium", "kind": "observation", "item_id": item_id, "file": seen[0]["file"],
                          "text": f"{item.title}: said {said}, photo shows {', '.join(item.option_text(x) for x in pv)}. Took the photo."})
        else:
            said = ", ".join(item.option_text(x) for x in st["parts"])
            shown = ", ".join(item.option_text(x) for x in pv)
            st.update(status="conflict", confidence=0.3, note=f"Conversation says {said}; photo shows {shown}.")
            flags.append({"severity": "high", "kind": "conflict", "item_id": item_id, "file": seen[0]["file"],
                          "text": f"{item.title}: conversation says {said}, photo shows {shown}."})
        st["evidence"] += [{"type": "photo", "file": e["file"], "seen": e["quote"]} for e in seen]

    # 3. what an installer would flag; things fixable on site become actions, unless a later photo of the
    #    same slot came back clean (photos are in upload order)
    for n, p in enumerate(photos):
        for o in p.get("observations", []):
            if o.get("fix_on_site") and o["severity"] in ("high", "medium"):
                # only the newest photo of a slot counts: a newer one either fixed it or carries its own action
                # ... or a newer photo landed in the slot the action asks for (the retake was done)
                target = {o.get("retake_slot")} - {None, "none", ""}
                newer = [q for q in photos[n + 1:] if set(q.get("slot_ids", [])) & (set(p.get("slot_ids", [])) | target)]
                flags.append({"severity": o["severity"], "kind": "fix", "item_id": None, "file": p["file"],
                              "text": o["text"], "action": o.get("action") or o["text"],
                              "resolved_by": newer[-1]["file"] if newer else None})
                continue
            if o["severity"] in ("high", "medium"):
                flags.append({"severity": o["severity"], "kind": "observation", "item_id": None, "file": p["file"],
                              "text": o["text"]})
    order = {"high": 0, "medium": 1, "low": 2}
    flags.sort(key=lambda f: order[f["severity"]])
    return state, flags
