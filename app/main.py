import json
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import agent, config, ingest, store, tools, visits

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


app.mount("/static", StaticFiles(directory=STATIC), name="static")


# ---------------------------------------------------------------- site visits (the copilot)
def _visit(fn, *a):
    try:
        return fn(*a)
    except KeyError as e:
        raise HTTPException(404, f"not found: {e}")
    except ValueError as e:
        raise HTTPException(400, str(e))


class VisitIn(BaseModel):
    name: str = ""


class ItemIn(BaseModel):
    parts: list[str] = []
    text: str = ""
    reason: str = ""
    status: str = "filled"
    unlock: bool = False
    teach: bool = False   # also keep the reason as a lesson for every future visit


@app.post("/api/visits")
def create_visit(body: VisitIn):
    return visits.create(body.name)


@app.get("/api/visits")
def list_visits():
    return visits.list_all()


@app.get("/api/visits/{vid}")
def get_visit(vid: str):
    return _visit(visits.get, vid)


@app.post("/api/visits/{vid}/photos")
async def upload_photos(vid: str, files: list[UploadFile] = File(...)):
    _visit(visits.get, vid)
    return {"saved": [_visit(visits.add_photo, vid, f.filename, await f.read()) for f in files]}


@app.get("/api/visits/{vid}/photos/{name}")
def get_photo(vid: str, name: str):
    return FileResponse(_visit(visits.photo_path, vid, name))


@app.post("/api/visits/{vid}/transcript")
def upload_transcript(vid: str, doc: dict):
    _visit(visits.get, vid)
    return {"segments": _visit(visits.set_transcript, vid, doc)}


@app.post("/api/visits/{vid}/voice")
async def upload_voice(vid: str, file: UploadFile = File(...)):
    import tempfile
    _visit(visits.get, vid)
    suffix = Path(file.filename or "note.webm").suffix or ".webm"
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(await file.read())
    try:
        return {"segments": visits.add_voice(vid, Path(tmp.name))}
    finally:
        Path(tmp.name).unlink(missing_ok=True)


@app.post("/api/visits/{vid}/checklist")
def upload_checklist(vid: str, doc: dict):
    _visit(visits.get, vid)
    return _visit(visits.set_checklist, vid, doc)


@app.post("/api/visits/{vid}/run")
def run_visit(vid: str):
    res = _visit(visits.run, vid)
    return {k: res[k] for k in ("visit", "run_id", "seconds", "counts", "gate", "trace")}


@app.get("/api/visits/{vid}/checklist")
def visit_checklist(vid: str):
    return _visit(visits.checklist_view, vid)


@app.patch("/api/visits/{vid}/items/{item_id}")
def correct_item(vid: str, item_id: str, body: ItemIn):
    res = _visit(visits.correct, vid, item_id, body.model_dump())
    return {"item": res["state"].get(item_id), "gate": res["gate"], "counts": res["counts"]}


@app.get("/api/visits/{vid}/gate")
def visit_gate(vid: str):
    return _visit(visits.result, vid)["gate"]


@app.get("/api/visits/{vid}/gate/say.mp3")
def visit_gate_audio(vid: str):
    return FileResponse(_visit(visits.say_audio, vid), media_type="audio/mpeg")


@app.get("/api/visits/{vid}/flags")
def visit_flags(vid: str):
    return _visit(visits.result, vid)["flags"]


@app.get("/api/visits/{vid}/export")
def visit_export(vid: str):
    return _visit(visits.export, vid)


@app.get("/api/lessons")
def list_lessons():
    from . import lessons
    return lessons.load()


@app.post("/api/lessons/{item_id}/check")
def check_lesson(item_id: str):
    """Re-run the item on every test visit with and without the lesson: fixed / broke / same."""
    from . import lessons
    from .checklist import default_checklist
    cl = default_checklist()
    if item_id not in cl.by_id:
        raise HTTPException(404, "unknown item")
    return lessons.lesson_impact(cl, item_id)


@app.delete("/api/lessons/{item_id}")
def delete_lesson(item_id: str):
    from . import lessons
    lessons.remove(item_id)
    return {"ok": True}


@app.get("/api/lab/results")
def lab_results():
    out = []
    for p in sorted((config.DATA_DIR / "lab" / "results").glob("*.json")):
        r = json.loads(p.read_text(encoding="utf-8"))
        if "transcripts" in r:
            out.append({"name": r.get("name", p.stem), "model": r.get("model"), "variant": r.get("variant"),
                        "transcripts": {n: {k: v for k, v in t.items() if k in ("n", "counts", "accuracy", "invented", "seconds", "trace")}
                                        for n, t in r["transcripts"].items()}})
    return out


@app.get("/phone")
def phone():
    return FileResponse(STATIC / "phone.html")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
