import json
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import agent, config, ingest, llm, store, tools

STATIC = Path(__file__).parent / "static"


def start_run(goal: str, trigger: str = "manual", role: str = "general") -> int:
    if role not in agent.load_roles():
        raise HTTPException(400, f"unknown role {role}")
    run_id = store.new_run(goal, trigger, role=role)
    threading.Thread(target=agent.run_agent, args=(run_id, goal, role), daemon=True).start()
    return run_id


def _watcher():
    while True:
        time.sleep(config.WATCH_SECONDS)
        try:
            res = ingest.sync()
            if res["changes"] and not res["first_sync"] and config.AUTO_RUN_ON_DROP:
                changed = ", ".join(f"{c['path']} ({c['change']})" for c in res["changes"][:20])
                start_run(f"New data arrived: {changed}. Check what it changes, record findings, act if needed.",
                          trigger="data_drop", role=config.DROP_AGENT_ROLE)
        except Exception as e:
            print("watcher error:", e)


@asynccontextmanager
async def lifespan(app: FastAPI):
    store.init()
    ingest.sync()
    if config.WATCH_SECONDS > 0:
        threading.Thread(target=_watcher, daemon=True).start()
    yield


app = FastAPI(title="hackkit", lifespan=lifespan)
# Lets a separate frontend (Next.js, Lovable, v0 export) call this API during the hack.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


class RunIn(BaseModel):
    goal: str
    role: str = "general"


class DecisionIn(BaseModel):
    decision: str  # approve | reject


@app.get("/api/health")
def health():
    return {"ok": True, "model": config.MODEL, "dry_run": config.DRY_RUN}


@app.post("/api/sync")
def sync():
    return ingest.sync()


@app.get("/api/agents")
def list_agents():
    return {n: {"description": r["description"], "tools": r["tools"] or "all"}
            for n, r in agent.load_roles().items()}


@app.post("/api/runs")
def create_run(body: RunIn):
    return {"run_id": start_run(body.goal, role=body.role)}


@app.get("/api/runs")
def list_runs():
    return store.q("SELECT * FROM runs ORDER BY id DESC LIMIT 50")


@app.get("/api/runs/{run_id}")
def get_run(run_id: int):
    runs = store.q("SELECT * FROM runs WHERE id=?", (run_id,))
    if not runs:
        raise HTTPException(404)
    return {**runs[0], "steps": store.q("SELECT * FROM steps WHERE run_id=? ORDER BY id", (run_id,))}


@app.get("/api/findings")
def findings():
    return store.q("SELECT * FROM findings ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 "
                   "WHEN 'medium' THEN 2 ELSE 3 END, id DESC")


@app.get("/api/approvals")
def approvals():
    return store.q("SELECT * FROM approvals ORDER BY status='pending' DESC, id DESC")


@app.post("/api/approvals/{aid}")
def decide(aid: int, body: DecisionIn):
    rows = store.q("SELECT * FROM approvals WHERE id=?", (aid,))
    if not rows or rows[0]["status"] != "pending":
        raise HTTPException(409, "not pending")
    if body.decision == "approve":
        try:
            result = tools.execute_approved(rows[0])
            status = "approved"
        except Exception as e:
            result, status = {"error": str(e)}, "failed"
    else:
        result, status = {}, "rejected"
    store.x("UPDATE approvals SET status=?, result=? WHERE id=?", (status, str(result), aid))
    store.log_step(rows[0]["run_id"], "human", f"{status}:{rows[0]['tool']}", result)
    return {"status": status, "result": result}


@app.get("/api/plan")
def latest_plan():
    """Most recent experiment plan from suggest_next_experiments: observed runs + ranked next runs."""
    rows = store.q("SELECT * FROM plans ORDER BY id DESC LIMIT 1")
    if not rows:
        return {"plan": None}
    return {"plan": json.loads(rows[0]["payload"]), "run_id": rows[0]["run_id"], "ts": rows[0]["ts"]}


@app.get("/api/summary")
def summary():
    one = lambda sql: store.q(sql)[0]["n"]  # noqa: E731
    return {
        "files": one("SELECT COUNT(*) n FROM files"),
        "drops": store.q("SELECT * FROM drops ORDER BY id DESC LIMIT 20"),
        "runs": one("SELECT COUNT(*) n FROM runs"),
        "findings_open": one("SELECT COUNT(*) n FROM findings WHERE status='open'"),
        "approvals_pending": one("SELECT COUNT(*) n FROM approvals WHERE status='pending'"),
        "tool_calls": one("SELECT COUNT(*) n FROM steps WHERE kind='tool_call'"),
        "usage_today": store.usage_today(),
        "model": config.MODEL,
        "dry_run": config.DRY_RUN,
    }


class FreshStatic(StaticFiles):
    """Static files that the browser re-checks on every load, so an edit to the page shows up on reload."""

    async def get_response(self, path, scope):
        r = await super().get_response(path, scope)
        r.headers["Cache-Control"] = "no-cache"
        return r


app.mount("/static", FreshStatic(directory=STATIC), name="static")


@app.get("/")
def landing():
    """The story of a visit, drawn as a blueprint; links into the app."""
    return FileResponse(STATIC / "landing" / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/app")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


def _lab(name: str) -> dict | None:
    p = config.DATA_DIR / "lab" / "results" / f"lab-{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


@app.get("/api/lab/synth")
def lab_synth():
    """Scores on the generated test visits (scripts/lab_run.py synth), for the landing page."""
    d = _lab("synth")
    if not d:
        raise HTTPException(404, "no lab run yet")
    return d


@app.get("/api/lab")
def lab_summary():
    """Headline numbers of the test lab: generated visits (and the held-out part) and Reonic's transcripts."""
    out = {}
    for name in ("synth", "reonic"):
        d = _lab(name)
        if d:
            out[name] = {k: d.get(k) for k in ("accuracy", "invented", "held_out", "by_trap", "by_trap_strict", "trap_names",
                                               "seconds_avg", "usd_avg", "models", "at")}
            out[name]["n"] = len(d.get("visits", []))
            out[name]["visits"] = [{"visit": v["visit"], "accuracy": v.get("accuracy"), "held_out": bool(v.get("held_out"))} for v in d.get("visits", [])]
            out[name]["misses"] = [{"visit": v["visit"], **m} for v in d.get("visits", []) for m in v.get("misses", [])][:60]
    return out


# ------------------------------------------------------------------ site visits
from fastapi import Request  # noqa: E402
from fastapi.responses import Response  # noqa: E402

from . import checklist as cl  # noqa: E402
from . import pipeline, visits  # noqa: E402

CHECKLISTS = config.ROOT / "checklists"


class VisitIn(BaseModel):
    name: str = ""
    checklist: dict | None = None      # any checklist built from Reonic's blocks
    checklist_name: str | None = None  # or one of the files in checklists/


class SourceIn(BaseModel):
    kind: str = "transcript"           # transcript | voice_note | message
    name: str = ""
    segments: list[dict] | None = None  # Reonic transcript format: [{speaker, text, timeSeconds}]
    text: str | None = None            # or plain text: one segment per non-empty line
    speaker: str = ""


class ValueIn(BaseModel):
    value: str | list | None = None
    na: bool = False  # not applicable


class NameIn(BaseModel):
    name: str


class SlotsIn(BaseModel):
    slots: list[str] | None = None


def _visit(vid: str) -> dict:
    st = visits.load(vid)
    if st is None:
        raise HTTPException(404, "no such visit")
    return st


def _start(vid: str, trigger: str) -> None:
    pipeline.request(vid, trigger)


@app.get("/api/checklists")
def checklists():
    """The checklists a visit can be started with. Any checklist built from Reonic's blocks works."""
    out = []
    for p in sorted(CHECKLISTS.glob("*.json")):
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            c = cl.compile_checklist(raw)
        except Exception:
            continue
        out.append({"id": p.stem, "name": c["name"] or " + ".join(dict.fromkeys(f["block"] for f in c["fields"]))[:60],
                    "type": c["type"], "blocks": list(dict.fromkeys(f["block"] for f in c["fields"])),
                    "questions": sum(1 for f in c["fields"] if f["fillable"] and f["type"] != "Image"),
                    "photo_slots": len(c["slots"])})
    return out


@app.get("/api/visits")
def visit_list():
    out = []
    for v in visits.listing():
        st = visits.load(v["id"]) or {}
        c = st.get("counts") or {}
        todo = c.get("conflict", 0) + c.get("needs_human", 0) + sum(1 for g in st.get("gaps") or [] if g.get("required"))
        out.append({**v, "stage": st.get("stage"), "counts": c, "to_decide": todo, "photos": len(st.get("photo_order") or []),
                    "sources": len(st.get("sources") or [])})
    return out


@app.patch("/api/visits/{vid}")
def visit_rename(vid: str, body: NameIn):
    _visit(vid)
    with visits.edit(vid) as st:
        st["name"] = body.name.strip()[:120] or st["name"]
    return {"ok": True}


@app.get("/api/eval")
def eval_results():
    """Scores of our own test visits (written by scripts/evaluate.py), for the page that shows how we know it works."""
    d = config.ROOT / "var" / "eval"
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("*.json"))] if d.exists() else []


@app.post("/api/visits")
def visit_create(body: VisitIn):
    checklist = body.checklist
    if checklist is None:
        files = sorted(CHECKLISTS.glob("*.json"))
        pick = next((p for p in files if p.stem == body.checklist_name), files[0] if files else None)
        if pick is None:
            raise HTTPException(400, "no checklist given and none in checklists/")
        checklist = json.loads(pick.read_text(encoding="utf-8"))
    if not isinstance(checklist.get("blocks"), list):
        raise HTTPException(400, "not a checklist: 'blocks' is missing")
    return {"id": visits.create(body.name, checklist)["id"]}


@app.get("/api/visits/{vid}")
def visit_get(vid: str, since: int = -1):
    if visits.version(vid) == since:  # nothing changed since the page last asked
        return {"unchanged": True, "version": since}
    st = _visit(vid)
    out = visits.public(st)
    comp = cl.compile_checklist(out.pop("checklist"))
    out["fields"] = comp["fields"]
    out["hidden"] = sorted(cl.hidden_fields(comp, st["items"]))  # by the checklist's own show / hide conditions
    out["checklist_name"] = comp["name"] or " + ".join(dict.fromkeys(f["block"] for f in comp["fields"]))[:60]
    out["ran"] = bool(st.get("ran", st.get("counts")))  # the whole checklist has been filled at least once
    if not isinstance(out.get("followups"), list):
        out["followups"] = []
    return out


@app.delete("/api/visits/{vid}")
def visit_delete(vid: str):
    visits.delete(vid)
    return {"ok": True}


@app.post("/api/visits/{vid}/photos")
async def visit_add_photo(vid: str, request: Request, name: str = "", run: bool = False):
    """Body = the image bytes. `run=true` processes the new photo straight away."""
    _visit(vid)
    try:
        photo = visits.add_photo(vid, await request.body(), name)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if run:
        _start(vid, "photo added")
    return photo


@app.get("/api/visits/{vid}/photos/{pid}")
def visit_photo(vid: str, pid: str, size: str = "keep"):
    path = visits.photo_path(vid, pid, size)
    if not path:
        raise HTTPException(404)
    return Response(path.read_bytes(), media_type="image/jpeg", headers={"Cache-Control": "max-age=86400"})


def _removable(vid: str) -> dict:
    st = _visit(vid)
    if st.get("stage") in ("running", "checking"):
        raise HTTPException(409, "The copilot is reading right now. Wait a moment, then remove it.")
    return st


@app.delete("/api/visits/{vid}/photos/{pid}")
def visit_photo_delete(vid: str, pid: str):
    """Removes a photo that should not be in this visit. The checklist is worked out again without it."""
    _removable(vid)
    if not visits.remove_photo(vid, pid):
        raise HTTPException(404, "no such photo")
    return {"ok": True, "checklist": pipeline.rebuild(vid, "photo removed")}


@app.delete("/api/visits/{vid}/sources/{sid}")
def visit_source_delete(vid: str, sid: str):
    """Removes a conversation, note or message, e.g. a transcript of the wrong visit."""
    _removable(vid)
    if not visits.remove_source(vid, sid):
        raise HTTPException(404, "no such conversation, note or message")
    return {"ok": True, "checklist": pipeline.rebuild(vid, "removed")}


@app.put("/api/visits/{vid}/photos/{pid}/slots")
def visit_place_photo(vid: str, pid: str, body: SlotsIn):
    try:
        pipeline.pin_photo(vid, pid, body.slots)
    except KeyError:
        raise HTTPException(404)
    return {"ok": True}


@app.post("/api/visits/{vid}/sources")
def visit_add_source(vid: str, body: SourceIn, run: bool = False):
    _visit(vid)
    segments = body.segments
    if segments is None:
        who = body.speaker or ("Consultant" if body.kind == "voice_note" else "Homeowner" if body.kind == "message" else "Speaker")
        segments = [{"speaker": who, "text": line} for line in (body.text or "").splitlines() if line.strip()]
    try:
        src = visits.add_source(vid, body.kind, body.name, segments)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if run:
        _start(vid, f"{body.kind} added")
    return {"id": src["id"], "segments": len(src["segments"])}


@app.post("/api/visits/{vid}/run")
def visit_run(vid: str):
    _visit(vid)
    _start(vid, "manual")
    return {"ok": True}


@app.post("/api/visits/{vid}/check")
def visit_check(vid: str):
    """While capturing: read the new photos and sort them into their slots, so the photo list can tick them off."""
    _visit(vid)
    pipeline.request(vid, "photos added", photos_only=True)
    return {"ok": True}


@app.get("/api/visits/{vid}/ask")
def visit_ask(vid: str):
    """A draft message asking the homeowner for the missing photos and answers. 503 if no model is available:
    the page then keeps its own plain list."""
    _visit(vid)
    try:
        return pipeline.ask_draft(vid)
    except Exception as e:
        raise HTTPException(503, str(e))


class AskIn(BaseModel):
    text: str
    channel: str = "copied"  # copied | email | shared


@app.post("/api/visits/{vid}/followups")
def visit_asked(vid: str, body: AskIn):
    """Keeps a record that the homeowner was asked for what is missing. Nothing is sent from here: the user sends
    the draft from their own mail or messenger."""
    _visit(vid)
    with visits.edit(vid) as st:
        asked = st["followups"] if isinstance(st.get("followups"), list) else []
        asked.append({"at": store.now(), "channel": body.channel, "text": body.text[:4000]})
        st["followups"] = asked
    return {"ok": True}


@app.put("/api/visits/{vid}/items/{item_id}")
def visit_set_item(vid: str, item_id: str, body: ValueIn):
    """A correction by the user. value=null hands the field back to the pipeline."""
    try:
        pipeline.set_item(vid, item_id, body.value, na=body.na)
    except KeyError:
        raise HTTPException(404, "no such field")
    except ValueError as e:
        raise HTTPException(400, str(e))
    if body.value is None and not body.na:
        _start(vid, "field handed back")
    return {"ok": True}


@app.get("/api/visits/{vid}/export")
def visit_export(vid: str):
    """The filled checklist as a JSON file: value, status, confidence and evidence per item, plus the flags."""
    st = _visit(vid)
    name = "".join(c if c.isalnum() else "_" for c in st["name"]).strip("_") or "visit"
    return JSONResponse(pipeline.export(vid), headers={"Content-Disposition": f'attachment; filename="{name}.checklist.json"'})


@app.get("/api/visits/{vid}/trace")
def visit_trace(vid: str):
    """Every step the pipeline took for this visit, newest run first: our proof it is not one prompt."""
    ids = (_visit(vid).get("runs") or [])[-20:][::-1]
    runs = [r for i in ids for r in store.q("SELECT * FROM runs WHERE id=?", (i,))]
    return [{**r, "steps": store.q("SELECT ts, kind, name, payload FROM steps WHERE run_id=? ORDER BY id", (r["id"],))} for r in runs]


class SayIn(BaseModel):
    text: str


def _heard(vid: str, text: str, mode: str = "", field: str = "") -> dict:
    if not text.strip():
        raise HTTPException(400, "nothing was said")
    if mode == "note":  # while capturing: keep it as a note, read it when the checklist is filled
        src = visits.add_source(vid, "voice_note", "Voice note", [{"speaker": "Consultant", "text": text.strip()}])
        with visits.edit(vid) as st:
            st["undo"] = {"said": text.strip(), "items": {}, "source": src["id"]}
        return {"text": text.strip(), "changed": [], "kept_as_note": True, "reply": "Note added."}
    out = pipeline.hear(vid, text.strip(), focus=field or None)
    if out["kept_as_note"]:
        _start(vid, "voice note")
    return out


@app.post("/api/visits/{vid}/transcribe")
async def visit_transcribe(vid: str, request: Request):
    """Body = a short recording. Returns only what was heard: the user reads it and decides whether to send it."""
    _visit(vid)
    try:
        return {"text": llm.transcribe(await request.body(), request.headers.get("content-type") or "audio/webm").strip()}
    except Exception as e:
        raise HTTPException(502, f"could not transcribe: {e}")


@app.post("/api/visits/{vid}/undo")
def visit_undo(vid: str):
    """Takes back the last thing said or typed."""
    _visit(vid)
    last = pipeline.undo_last(vid)
    if not last:
        raise HTTPException(409, "nothing to take back")
    if last.get("items") == {} and _visit(vid).get("ran"):  # it had been read as a note: recompute without it
        _start(vid, "undo")
    return {"ok": True, "said": last.get("said", "")}


@app.post("/api/visits/{vid}/voice")
async def visit_voice(vid: str, request: Request, mode: str = "", field: str = ""):
    """Body = a short recording. It is transcribed, then treated as a correction or a note."""
    _visit(vid)
    try:
        text = llm.transcribe(await request.body(), request.headers.get("content-type") or "audio/webm")
    except Exception as e:
        raise HTTPException(502, f"could not transcribe: {e}")
    return _heard(vid, text, mode, field)


@app.post("/api/visits/{vid}/say")
def visit_say(vid: str, body: SayIn, mode: str = "", field: str = ""):
    """The same as /voice, for typed input."""
    _visit(vid)
    return _heard(vid, body.text, mode, field)
