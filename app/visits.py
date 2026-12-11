"""A site visit: its checklist, photos, text sources (transcript, voice notes, messages) and the filled state.

One JSON document per visit in SQLite, photo files on disk. Every change goes through `edit()`, which holds a
per-visit lock so pipeline threads and user corrections never overwrite each other.
"""
import json
import threading
import uuid
from collections import defaultdict
from contextlib import contextmanager

from . import config, photos, store

_locks: dict[str, threading.RLock] = defaultdict(threading.RLock)
TEXT_KINDS = ("transcript", "voice_note", "message")


def _dir(vid: str):
    d = config.VISITS_DIR / vid
    d.mkdir(parents=True, exist_ok=True)
    return d


def create(name: str, checklist: dict) -> dict:
    vid = uuid.uuid4().hex[:10]
    st = {"id": vid, "name": name or "Site visit", "created": store.now(), "updated": store.now(), "version": 0,
          "stage": "idle", "progress": [], "checklist": checklist, "sources": [], "photos": {}, "photo_order": [],
          "items": {}, "candidates": {"photo": {}, "text": {}}, "flags": [], "followups": [], "run_id": None, "ran": False}
    store.x("INSERT INTO visits (id, name, created, updated, version, state) VALUES (?,?,?,?,?,?)",
            (vid, st["name"], st["created"], st["updated"], 0, json.dumps(st, ensure_ascii=False)))
    return st


def load(vid: str) -> dict | None:
    rows = store.q("SELECT state FROM visits WHERE id=?", (vid,))
    return json.loads(rows[0]["state"]) if rows else None


def version(vid: str) -> int | None:
    rows = store.q("SELECT version FROM visits WHERE id=?", (vid,))
    return rows[0]["version"] if rows else None


def listing() -> list[dict]:
    return store.q("SELECT id, name, created, updated FROM visits ORDER BY created DESC")


@contextmanager
def edit(vid: str):
    """Load, let the caller change, save. Keep the body short: never call a model inside."""
    with _locks[vid]:
        st = load(vid)
        if st is None:
            raise KeyError(vid)
        yield st
        st["version"] += 1
        st["updated"] = store.now()
        store.x("UPDATE visits SET name=?, updated=?, version=?, state=? WHERE id=?",
                (st["name"], st["updated"], st["version"], json.dumps(st, ensure_ascii=False, default=str), vid))


def delete(vid: str) -> None:
    """The visit and its photo files."""
    import shutil
    store.x("DELETE FROM visits WHERE id=?", (vid,))
    d = (config.VISITS_DIR / vid).resolve()
    if d.parent == config.VISITS_DIR.resolve() and d.is_dir():
        shutil.rmtree(d, ignore_errors=True)


# ------------------------------------------------------------------ photos
def add_photo(vid: str, raw: bytes, name: str = "") -> dict:
    """Store an upload. Raises ValueError if the bytes are not an image."""
    try:
        p = photos.prepare(raw)
    except Exception as e:
        raise ValueError(f"not a readable image: {e}") from e
    pid = uuid.uuid4().hex[:8]
    d = _dir(vid)
    for kind in ("keep", "model", "thumb"):
        (d / f"{pid}.{kind}.jpg").write_bytes(p[kind])
    with edit(vid) as st:
        n = max([int(p["alias"][1:]) for p in st["photos"].values() if p["alias"][1:].isdigit()] or [0]) + 1  # never reused after a delete
        st["photos"][pid] = {"id": pid, "alias": f"P{n:02d}", "name": name, "w": p["w"], "h": p["h"],
                             "metrics": p["metrics"], "dhash": p["dhash"], "analysis": None, "duplicate_of": None,
                             "added": store.now()}
        st["photo_order"].append(pid)
        return st["photos"][pid]


def photo_path(vid: str, pid: str, kind: str = "keep"):
    p = config.VISITS_DIR / vid / f"{pid}.{kind if kind in ('keep', 'model', 'thumb') else 'keep'}.jpg"
    return p if p.is_file() else None


# ------------------------------------------------------------------ text sources
def add_source(vid: str, kind: str, name: str, segments: list[dict]) -> dict:
    """segments: [{speaker, text, timeSeconds?}] (Reonic transcript format). A voice note or message is one
    or more segments from a single speaker."""
    if kind not in TEXT_KINDS:
        raise ValueError(f"unknown source kind {kind}")
    segs = [{"i": i, "t": s.get("timeSeconds"), "speaker": str(s.get("speaker") or "Speaker"),
             "text": str(s.get("text") or "").strip()} for i, s in enumerate(segments)]
    segs = [s for s in segs if s["text"]]
    if not segs:
        raise ValueError("source has no text")
    with edit(vid) as st:
        n = max([int(s["id"][1:]) for s in st["sources"] if s["id"][1:].isdigit()] or [0]) + 1  # never reused after a delete
        src = {"id": f"{kind[0]}{n}", "kind": kind, "name": name or kind, "segments": segs,
               "roles": None, "read": False, "added": store.now()}
        st["sources"].append(src)
        return src


def remove_photo(vid: str, pid: str) -> bool:
    """The photo and everything read from it. The checklist is rebuilt by the caller."""
    with edit(vid) as st:
        if pid not in st["photos"]:
            return False
        st["photos"].pop(pid)
        st["photo_order"] = [i for i in st["photo_order"] if i != pid]
        st["candidates"]["photo"].pop(pid, None)
        (st.get("pins") or {}).pop(pid, None)
        st["unsorted"] = [i for i in st.get("unsorted") or [] if i != pid]
        for p in st["photos"].values():
            if p.get("duplicate_of") == pid:
                p["duplicate_of"] = None
    for kind in ("keep", "model", "thumb"):
        f = config.VISITS_DIR / vid / f"{pid}.{kind}.jpg"
        if f.is_file():
            f.unlink()
    return True


def remove_source(vid: str, sid: str) -> bool:
    """A conversation, voice note or message and everything read from it."""
    with edit(vid) as st:
        if not any(s["id"] == sid for s in st["sources"]):
            return False
        st["sources"] = [s for s in st["sources"] if s["id"] != sid]
        for kind in ("text", "said"):
            (st["candidates"].get(kind) or {}).pop(sid, None)
        if (st.get("undo") or {}).get("source") == sid:
            st.pop("undo")
    return True


def public(st: dict) -> dict:
    """What the UI gets: everything except internal candidate lists."""
    return {k: v for k, v in st.items() if k != "candidates"}
