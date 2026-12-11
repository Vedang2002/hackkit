"""Site visits: files on disk + the full pipeline run.

A visit is a folder under DATA_DIR/visits/<id>/ with photos/, transcript.json (Reonic format, segments) and
result.json (last run). Planner corrections live in locks.json and survive every re-run.
Re-running is cheap: model calls are cached by input, so only new photos / new speech hit the model.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path

from . import config, llm, store
from .checklist import Checklist, default_checklist
from .pipeline import gate as gate_step, photos as photo_steps, reconcile, transcript

ROOT = config.DATA_DIR / "visits"
IMG = {".jpg", ".jpeg", ".png", ".webp"}


def _dir(vid: str) -> Path:
    if not re.fullmatch(r"[a-z0-9-]{3,40}", vid):
        raise ValueError("bad visit id")
    return ROOT / vid


def _read(p: Path, default):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def _write(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def create(name: str = "", vid: str | None = None) -> dict:
    vid = vid or uuid.uuid4().hex[:8]
    d = _dir(vid)
    (d / "photos").mkdir(parents=True, exist_ok=True)
    meta = {"id": vid, "name": name or vid, "created": store.now()}
    _write(d / "visit.json", meta)
    return meta


def get(vid: str) -> dict:
    d = _dir(vid)
    if not (d / "visit.json").exists():
        raise KeyError(vid)
    meta = _read(d / "visit.json", {})
    meta["photos"] = sorted(p.name for p in (d / "photos").iterdir() if p.suffix.lower() in IMG)
    meta["segments"] = len(_read(d / "transcript.json", {"segments": []})["segments"])
    meta["has_result"] = (d / "result.json").exists()
    return meta


def list_all() -> list:
    if not ROOT.exists():
        return []
    return [get(p.name) for p in sorted(ROOT.iterdir()) if (p / "visit.json").exists()]


def add_photo(vid: str, filename: str, data: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in IMG:
        raise ValueError(f"not an image: {filename}")
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", Path(filename).name)[:80]
    (_dir(vid) / "photos" / safe).write_bytes(data)
    return safe


def photo_path(vid: str, name: str) -> Path:
    p = _dir(vid) / "photos" / Path(name).name
    if not p.exists():
        raise KeyError(name)
    return p


def set_transcript(vid: str, doc: dict) -> int:
    segs = doc.get("segments")
    if not isinstance(segs, list) or not all("text" in s for s in segs):
        raise ValueError("expected Reonic transcript JSON with segments[].text")
    _write(_dir(vid) / "transcript.json", doc)
    return len(segs)


def add_voice(vid: str, audio: Path, speaker: str = "Consultant (voice note)") -> int:
    """Transcribe a voice note and append it as segments (one per sentence) after the existing transcript."""
    text = llm.transcribe(audio)["text"]
    doc = _read(_dir(vid) / "transcript.json", {"meetingName": "voice notes", "segments": []})
    t0 = (doc["segments"][-1].get("timeSeconds", 0) + 5) if doc["segments"] else 0
    for k, s in enumerate(x.strip() for x in re.split(r"(?<=[.!?])\s+", text) if x.strip()):
        doc["segments"].append({"speaker": speaker, "timeSeconds": t0 + k, "text": s})
    _write(_dir(vid) / "transcript.json", doc)
    return len(doc["segments"])


# ---------------------------------------------------------------- the pipeline
def run_pipeline(cl: Checklist, segments: list, paths: list, locks: dict | None = None) -> dict:
    """S1-S2 photos and S3-S5 conversation run side by side, then S6 merge, S7 needs, S8 gate."""
    def talk(_):
        return transcript.extract_v3(cl, segments) if segments else {"answers": [], "roles": {}}

    def pics(_):
        return photo_steps.process(cl, paths) if paths else []

    ext, photos = llm.parallel(lambda f: f(None), [talk, pics], workers=2)
    with llm.span("S5 verify answers (Python)") as s:
        state, dropped = reconcile.verify_answers(cl, ext["answers"], segments)
        s.update(output={"dropped": len(dropped)})
    with llm.span("S6 merge photos (Python)") as s:
        state, flags = reconcile.merge_photos(cl, state, photos)
        s.update(output={"flags": len(flags)})
    needs = gate_step.photo_needs(cl, state)
    with llm.span("S8 gate (Python)") as s:
        state = gate_step.apply_needs(cl, state, needs)
        state = apply_locks(cl, state, locks or {})
        g = gate_step.gate(cl, state, flags)
        s.update(output={"safe_to_leave": g["safe_to_leave"], "blocking": g["blocking"]})
    return {"state": state, "flags": flags, "photos": photos, "dropped": dropped, "gate": g,
            "roles": ext.get("roles", {}), "needs": needs}


def apply_locks(cl: Checklist, state: dict, locks: dict) -> dict:
    """A planner's correction wins over everything the pipeline found, and is kept in the item's history."""
    for item_id, lk in locks.items():
        if item_id not in cl.by_id:
            continue
        st = state.setdefault(item_id, {"parts": [], "text": "", "files": {}, "history": [], "evidence": []})
        st.update(parts=lk.get("parts", st.get("parts", [])), text=lk.get("text", st.get("text", "")),
                  status=lk.get("status", "filled"), locked=True, confidence=1.0,
                  note=("Set by planner. " + lk.get("reason", "")).strip())
        st.setdefault("history", []).append({"time": None, "kind": "planner", "label": "set by planner", "weight": 9,
                                             "parts": st["parts"], "text": st["text"], "quote": lk.get("reason", ""),
                                             "segments": [], "role": "planner", "speaker": None, "source": "planner",
                                             "grounding": 1.0})
    return state


def checklist_for(vid: str) -> Checklist:
    """The visit's own checklist template if one was uploaded, else the default one."""
    own = _dir(vid) / "checklist.json"
    return Checklist.load(own) if own.exists() else default_checklist()


def set_checklist(vid: str, doc: dict) -> dict:
    """Use a different checklist template for this visit (Reonic format). Validated by parsing it."""
    cl = Checklist(doc, "upload")
    if not cl.items:
        raise ValueError("checklist has no fillable items")
    _write(_dir(vid) / "checklist.json", doc)
    (_dir(vid) / "result.json").unlink(missing_ok=True)
    (_dir(vid) / "locks.json").unlink(missing_ok=True)
    return {"items": len(cl.items), "photo_slots": len(cl.slots()), "signatures": len(cl.signatures)}


def run(vid: str) -> dict:
    d = _dir(vid)
    meta = get(vid)
    cl = checklist_for(vid)
    segments = _read(d / "transcript.json", {"segments": []})["segments"]
    paths = sorted((d / "photos" / p for p in meta["photos"]), key=lambda p: p.stat().st_mtime)   # upload order
    locks = _read(d / "locks.json", {})
    run_id = store.new_run(f"Site visit {meta['name']}: fill the checklist", trigger="visit", role="pipeline")
    store.log_step(run_id, "input", "visit", {"photos": len(paths), "segments": len(segments), "locks": len(locks)})
    t0 = time.time()
    try:
        with llm.span(f"visit {meta['name']}", as_type="chain", input={"visit": vid, "photos": len(paths),
                      "segments": len(segments)}, session_id=f"visit-{vid}", tags=["visit"]) as root:
            res = run_pipeline(cl, segments, paths, locks)
            root.update(output={"gate": res["gate"]["say"], "flags": len(res["flags"])})
            res["trace"] = llm.current_trace_url()
    except Exception as e:
        store.end_run(run_id, "failed", str(e)[:300])
        raise
    finally:
        llm.flush()
    res.update(visit=vid, run_id=run_id, seconds=round(time.time() - t0, 1), model=config.MODEL)
    counts = {}
    for st in res["state"].values():
        counts[st["status"]] = counts.get(st["status"], 0) + 1
    res["counts"] = counts
    for name, payload in [("photos sorted + read", {"photos": len(res["photos"])}),
                          ("answers checked", {"counts": counts, "dropped_quotes": len(res["dropped"])}),
                          ("flags", {"n": len(res["flags"]), "high": sum(f["severity"] == "high" for f in res["flags"])}),
                          ("gate", {"say": res["gate"]["say"], "safe_to_leave": res["gate"]["safe_to_leave"]})]:
        store.log_step(run_id, "step", name, payload)
    store.end_run(run_id, "done", res["gate"]["say"])
    _write(d / "result.json", res)
    return res


def result(vid: str) -> dict:
    res = _read(_dir(vid) / "result.json", None)
    if res is None:
        raise KeyError("not run yet")
    return res


def checklist_view(vid: str) -> dict:
    """The checklist tree with each item's value, status, confidence, evidence, note, history."""
    cl = checklist_for(vid)
    res = result(vid)
    state = res["state"]
    blocks = []
    for b in cl.raw["blocks"]:
        segs = []
        for s in b["segments"]:
            items = []
            for it in s["items"]:
                item = cl.by_id.get(it["id"])
                if not item:
                    continue
                st = state.get(item.id, {})
                items.append({"id": item.id, "type": item.type, "title": item.title, "required": item.required,
                              "options": [{"id": o["id"], "title": item.option_text(o["id"])} for o in item.options],
                              "value": {"parts": st.get("parts", []),
                                        "labels": [item.option_text(p) for p in st.get("parts", [])],
                                        "text": st.get("text", ""), "files": st.get("files", {})},
                              "status": st.get("status", "missing"), "confidence": st.get("confidence", 0.0),
                              "note": st.get("note", ""), "locked": st.get("locked", False),
                              "evidence": st.get("evidence", []), "history": st.get("history", []),
                              "result": st})   # same per-item state under one key (frontend API mode)
            segs.append({"name": s.get("name", ""), "items": items})
        blocks.append({"name": b.get("name", ""), "segments": segs})
    meta = get(vid)
    segments = _read(_dir(vid) / "transcript.json", {"segments": []})["segments"]
    return {"visit": vid, "title": meta["name"], "blocks": blocks, "signatures": [s.title for s in cl.signatures],
            "segments": segments, "roles": res.get("roles", {}), "gate": res.get("gate"), "counts": res.get("counts"),
            "trace": res.get("trace"), "seconds": res.get("seconds"), "photos": meta["photos"]}


def correct(vid: str, item_id: str, body: dict) -> dict:
    """Planner fixes one field. Stored as a lock, then the visit is re-run (cached, so only cheap Python + S7)."""
    cl = checklist_for(vid)
    item = cl.by_id.get(item_id)
    if not item:
        raise KeyError(item_id)
    valid = {o["id"] for o in item.options}
    lk = {"parts": [p for p in body.get("parts", []) if p in valid], "text": body.get("text", ""),
          "reason": body.get("reason", ""), "status": body.get("status", "filled"), "at": store.now()}
    if body.get("teach") and lk["reason"].strip():
        from . import lessons
        lessons.add(item_id, lk["reason"], source=vid)
    locks = _read(_dir(vid) / "locks.json", {})
    if body.get("unlock"):
        locks.pop(item_id, None)
    else:
        locks[item_id] = lk
    _write(_dir(vid) / "locks.json", locks)
    return run(vid)


def export(vid: str) -> dict:
    return checklist_for(vid).to_reonic(result(vid)["state"])


def say_audio(vid: str) -> Path:
    """The gate's next instruction as speech (mp3), cached per text."""
    import hashlib
    text = result(vid)["gate"]["say"]
    out = _dir(vid) / "audio" / (hashlib.sha1(text.encode()).hexdigest()[:12] + ".mp3")
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        llm.speak(text, out)
    return out
