"""The site-visit pipeline: separate steps, each logged to the trace, none of them one giant prompt.

  compile checklist → read each photo (what it shows, where it belongs, which fields it answers) → sort photos
  into slots → who is who → read each text source per checklist segment (quotes checked by code)
  → audit every answer against its evidence → cross-check sources → photos against what was said
  → the checklist's own photo-quality item → validate → flags

Every step is idempotent and skips work already done, so "add a photo" or "add a voice note" is just another
run(): only the new photo or the new source goes to a model. Human answers are never overwritten.
"""
import difflib
import hashlib
import json
import re
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from . import checklist as cl
from . import config, llm, photos, store, visits

HERE = Path(__file__).parent
MIN_SLOT_CONF, MIN_ANSWER_CONF, SURE_PHOTO, DUP_BITS, SHORT_SOURCE = 0.5, 0.6, 0.75, 6, 2500
ROLES = ("consultant", "homeowner", "household", "third_party", "media")
_running: dict[str, threading.Lock] = defaultdict(threading.Lock)
_want: dict[str, str] = {}  # visit -> "photos" | "full": the one run that is waiting for it


def request(vid: str, trigger: str = "manual", photos_only: bool = False) -> None:
    """Run in the background. If a run is already waiting for this visit, it will pick up whatever is new.
    photos_only: just read and sort the new photos, so the capture page can tick off its photo list."""
    kind = "photos" if photos_only else "full"
    if vid in _want:
        if kind == "full":
            _want[vid] = "full"
        return
    _want[vid] = kind
    threading.Thread(target=run, args=(vid, trigger), daemon=True).start()


def _prompt(name: str) -> str:
    knowledge = (HERE / "knowledge" / "domain.md").read_text(encoding="utf-8")
    return (HERE / "prompts" / f"{name}.md").read_text(encoding="utf-8").replace("{{knowledge}}", knowledge)


def _pool(fn, things: list) -> list:
    if not things:
        return []
    with ThreadPoolExecutor(max_workers=config.PIPELINE_WORKERS) as ex:
        return list(ex.map(llm.in_context(fn), things))


def _num(x, default=0.0) -> float:
    try:
        return max(0.0, min(1.0, float(x)))
    except (TypeError, ValueError):
        return default


def _strs(x, limit=12) -> list[str]:
    return [str(v).strip() for v in (x if isinstance(x, list) else []) if str(v).strip()][:limit]


def _key(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:16]


@contextmanager
def _step(vid: str, run_id: int, key: str, label: str):
    """Show the step in the UI while it runs, then log it to the trace with its duration."""
    t0, info, status = time.time(), {}, "done"
    with visits.edit(vid) as st:
        st["progress"] = [p for p in st["progress"] if p["key"] != key] + [{"key": key, "label": label, "status": "running"}]
    try:
        with llm.span(key, metadata={"label": label}) as obs:
            yield info
            obs.update(output=info.get("detail") or None)
    except Exception as e:
        status, info["error"] = "error", f"{type(e).__name__}: {e}"
        raise
    finally:
        secs = round(time.time() - t0, 1)
        with visits.edit(vid) as st:
            for p in st["progress"]:
                if p["key"] == key:
                    p.update(status=status, seconds=secs, detail=info.get("detail", ""), error=info.get("error"))
        store.log_step(run_id, key, label, {"seconds": secs, **info})


# ------------------------------------------------------------------ step 2 · read each photo (vision)
def _clean_photo(data: dict, comp: dict, photo: dict) -> dict:
    slots = []
    for s in data.get("slots") if isinstance(data.get("slots"), list) else []:
        hit = comp["slots"].get(str((s or {}).get("slot", "")).strip().upper()) if isinstance(s, dict) else None
        if hit and hit[1]["id"] not in [x["slot"] for x in slots]:
            slots.append({"slot": hit[1]["id"], "alias": hit[1]["alias"], "confidence": _num(s.get("confidence"), 0.5),
                          "why": str(s.get("why") or "")[:200]})
    issues = list(dict.fromkeys(photo["metrics"]["measured_issues"] + _strs(data.get("quality_issues"))))
    return {"subject": str(data.get("subject") or "photo")[:80], "shows": str(data.get("shows") or "")[:400],
            "slots": slots[:2], "observations": _strs(data.get("observations")), "hidden": _strs(data.get("hidden"), 6),
            "readable": [{"what": str(r.get("what") or "")[:40], "text": str(r.get("text") or "")[:80]}
                         for r in data.get("readable") or [] if isinstance(r, dict) and r.get("text")][:8],
            "risks": [{"level": r.get("level") if r.get("level") in ("high", "medium", "low") else "medium",
                       "text": str(r.get("text") or "")[:240]}
                      for r in data.get("risks") or [] if isinstance(r, dict) and r.get("text")][:4],
            "issues": issues,  # a photo that measures as blurred is not documentation, whatever the model makes of it
            "usable": bool(data.get("usable", True)) and "blurry" not in photo["metrics"]["measured_issues"]}


def read_photos(vid: str, run_id: int) -> int:
    st = visits.load(vid)
    comp = cl.compile_checklist(st["checklist"])
    todo = [st["photos"][i] for i in st["photo_order"] if not st["photos"][i]["analysis"]]
    if not todo:
        return 0
    system = _prompt("photo")
    slot_text = "\n".join(cl.describe_slot(f, s) for f, s in comp["slots"].values()) or "(this checklist has no photo slots)"
    field_text = "\n".join(cl.describe(f) for g in cl.groups(comp) for f in g) or "(none)"

    def one(p):
        meta, found = {}, {}
        try:
            data = llm.json_call(system, f"Photo slots of this checklist:\n{slot_text}\n\nFields of this checklist:\n{field_text}"
                                         f"\n\nMeasured by code: {json.dumps(p['metrics'])}\n\nDescribe the attached photo as JSON.",
                                 images=[visits.photo_path(vid, p["id"], "model").read_bytes()],
                                 model=config.MODEL_VISION, max_tokens=1400, meta=meta, effort=config.EFFORT["vision"])
            a = _clean_photo(data, comp, p)
            for x in (data.get("answers") or []) if a["usable"] else []:  # what this photo itself answers
                f = comp["by_alias"].get(str(x.get("field", "")).strip().upper()) if isinstance(x, dict) else None
                value = cl.clean_value(f, x.get("value")) if f and f["type"] != "Image" else None
                if value is not None:
                    found[f["id"]] = {"origin": "photo", "label": f'photo {p["alias"]}', "value": value, "basis": "photo",
                                      "confidence": _num(x.get("confidence"), 0.5), "superseded": [], "note": "",
                                      "evidence": [{"type": "photo", "photo": p["id"], "note": str(x.get("why") or "")[:240]}]}
        except Exception as e:  # one unreadable photo must not stop the visit
            a = {"subject": "could not be read", "shows": "", "slots": [], "observations": [], "hidden": [], "readable": [],
                 "risks": [], "issues": p["metrics"]["measured_issues"], "usable": False, "error": f"{type(e).__name__}: {e}"}
        with visits.edit(vid) as s2:
            s2["photos"][p["id"]]["analysis"] = a
            s2["candidates"]["photo"][p["id"]] = found
        store.log_step(run_id, "photo", p["alias"], {"subject": a["subject"], "slots": [s["alias"] for s in a["slots"]],
                                                     "issues": a["issues"], "answers": [comp["by_id"][k]["alias"] for k in found],
                                                     "error": a.get("error"), **meta})

    _pool(one, todo)
    return len(todo)


# ------------------------------------------------------------------ step 3 · sort photos into slots (code)
def sort_photos(vid: str) -> None:
    """Near-duplicates, slot limits, required slots left empty. A photo the user placed stays where they put it."""
    with visits.edit(vid) as st:
        comp = cl.compile_checklist(st["checklist"])
        order = [st["photos"][i] for i in st["photo_order"]]
        for i, p in enumerate(order):
            p["duplicate_of"] = next((q["id"] for q in order[:i] if photos.hamming(p["dhash"], q["dhash"]) <= DUP_BITS), None)
        pins, wants = st.setdefault("pins", {}), defaultdict(list)
        for p in order:
            if p["id"] in pins:
                for sid in pins[p["id"]]:
                    wants[sid].append((1.0, p, "Placed by the user"))
            else:
                for a in (p["analysis"] or {}).get("slots", []):
                    if a["confidence"] >= MIN_SLOT_CONF:
                        wants[a["slot"]].append((a["confidence"], p, a["why"]))
        placed = set()
        for f in comp["fields"]:
            if f["type"] != "Image" or (st["items"].get(f["id"]) or {}).get("na"):
                continue
            value, ev, empty, weak = {}, [], [], []
            for s in f["slots"]:
                picked = sorted(wants[s["id"]], key=lambda c: -c[0])
                good = [c for c in picked if (c[1]["analysis"] or {}).get("usable", True) or c[1]["id"] in pins]
                picked = (good or picked)[:s["max"]]  # an unusable photo only stands in a slot nothing better is in: "take it again"
                if not picked and s["required"]:
                    empty.append(s["title"])
                for conf, p, why in picked:
                    value.setdefault(s["id"], []).append(p["id"])
                    placed.add(p["id"])
                    ev.append({"type": "photo", "photo": p["id"], "slot": s["id"], "note": why, "confidence": conf})
                    if not (p["analysis"] or {}).get("usable", True):
                        weak.append(p["alias"])
            status = "missing" if empty or not value else "needs_human" if weak else "filled"
            note = (("No photo for: " + "; ".join(empty) + ". ") if empty else "") + (
                f"Photo quality is poor ({', '.join(weak)}): retake if possible." if weak else "")
            st["items"][f["id"]] = _item(f, value or None, status, min((e["confidence"] for e in ev), default=0.0), ev, note)
        st["unsorted"] = [p["id"] for p in order if p["id"] not in placed]


def _item(f: dict, value, status: str, confidence: float, evidence=(), note: str = "", **extra) -> dict:
    return {"value": value, "display": cl.display(f, value), "status": status, "confidence": round(confidence, 2),
            "evidence": list(evidence), "note": " ".join(note.split()), "source": "pipeline", **extra}


# ------------------------------------------------------------------ step 5 · who is speaking
def _lines(src: dict) -> str:
    roles = src.get("roles") or {}
    return "\n".join(f'[{s["i"]}] {s["speaker"]} ({(roles.get(s["speaker"]) or {}).get("role", "unknown")}): {s["text"]}'
                     for s in src["segments"])


def identify_speakers(vid: str, run_id: int) -> int:
    todo = [s for s in visits.load(vid)["sources"] if s["roles"] is None]
    for src in todo:
        speakers, meta = sorted({s["speaker"] for s in src["segments"]}), {}
        if src["kind"] != "transcript" or len(speakers) < 2:  # a voice note is the consultant, a message the homeowner
            roles = {sp: {"role": "homeowner" if src["kind"] == "message" else "consultant", "name": ""} for sp in speakers}
        else:
            try:
                got = llm.json_call(_prompt("roles"), _lines(src) + "\n\nReply as JSON.", model=config.MODEL_FAST,
                                    max_tokens=400, meta=meta, effort=config.EFFORT["fast"]).get("speakers") or {}
            except Exception as e:
                got, meta["error"] = {}, f"{type(e).__name__}: {e}"
            roles = {sp: {"role": r if (r := (got.get(sp) or {}).get("role")) in ROLES else "third_party",
                          "name": str((got.get(sp) or {}).get("name") or "")[:60]} for sp in speakers}
        with visits.edit(vid) as st:
            next(s for s in st["sources"] if s["id"] == src["id"])["roles"] = roles
        store.log_step(run_id, "speakers", src["id"], {"roles": {k: v["role"] for k, v in roles.items()}, **meta})
    return len(todo)


# ------------------------------------------------------------------ step 6 · read each text source, quotes verified
def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", str(text).lower()).split())


def _find(src: dict, by_i: dict, i, quote: str) -> int | None:
    """Where the quote really is: the cited line, else a neighbour, else anywhere (exact only). None = not in the source."""
    q = _norm(quote)
    if len(q) < 3:
        return None
    try:
        i = int(i)
    except (TypeError, ValueError):
        i = -99
    for j in sorted(by_i, key=lambda j: abs(j - i)):
        if abs(j - i) > 3:
            break
        t = _norm(by_i[j]["text"])
        m = difflib.SequenceMatcher(None, q, t, autojunk=False).find_longest_match(0, len(q), 0, len(t))
        if q in t or (len(q) >= 12 and m.size >= 0.8 * len(q)):
            return j
    return next((j for j, s in by_i.items() if q in _norm(s["text"])), None)


def _verified(src: dict, by_i: dict, cited) -> list[dict]:
    out = []
    for e in cited if isinstance(cited, list) else []:
        j = _find(src, by_i, e.get("segment"), e.get("quote") or "") if isinstance(e, dict) else None
        if j is not None and j not in [x["segment"] for x in out]:
            s = by_i[j]
            out.append({"type": src["kind"], "source": src["id"], "segment": j, "t": s["t"], "speaker": s["speaker"],
                        "role": ((src.get("roles") or {}).get(s["speaker"]) or {}).get("role"),
                        "quote": str(e["quote"]).strip()[:300], **({"note": str(e["why"])[:200]} if e.get("why") else {})})
    return out


def _clean_answers(data: dict, comp: dict, src: dict, allowed: set) -> dict:
    out, by_i = {}, {s["i"]: s for s in src["segments"]}
    for a in data.get("answers") or []:
        f = comp["by_alias"].get(str(a.get("field", "")).strip().upper()) if isinstance(a, dict) else None
        if not f or f["id"] not in allowed:
            continue
        value, ev = cl.clean_value(f, a.get("value")), _verified(src, by_i, a.get("evidence"))
        if value is None and not ev:
            continue
        note, conf = str(a.get("note") or "")[:300], _num(a.get("confidence"), 0.5)
        if value is not None and not ev:  # an answer whose quote is not in the source can never count as filled
            note, conf = (note + " The quote for this answer could not be found in the source.").strip(), min(conf, 0.3)
        out[f["id"]] = {"origin": src["id"], "value": value, "confidence": conf, "evidence": ev, "note": note,
                        "basis": a.get("basis") if a.get("basis") in ("measured", "document", "corrected", "stated",
                                                                      "estimated", "inferred") else "stated",
                        "superseded": _verified(src, by_i, a.get("superseded"))}
    return out


def read_sources(vid: str, run_id: int) -> int:
    st = visits.load(vid)
    comp = cl.compile_checklist(st["checklist"])
    todo = [s for s in st["sources"] if not s["read"]]
    everything = [f for g in cl.groups(comp) for f in g]
    jobs = [(src, g) for src in todo
            for g in ([everything] if sum(len(x["text"]) for x in src["segments"]) < SHORT_SOURCE else cl.groups(comp))]
    jobs += [(src, None) for src in todo]  # one more pass per source: risks that were said and that no field asks for
    system = _prompt("conversation")

    def risks(src):
        meta, by_i, out = {}, {s["i"]: s for s in src["segments"]}, []
        try:
            got = llm.json_call(_prompt("said"), f'Source: {src["kind"].replace("_", " ")} "{src["name"]}"\n\n{_lines(src)}\n\nReply as JSON.',
                                model=config.MODEL_READ, max_tokens=900, meta=meta, effort=config.EFFORT["read"]).get("risks") or []
            for x in got if isinstance(got, list) else []:
                ev = _verified(src, by_i, x.get("evidence")) if isinstance(x, dict) else []
                if ev and str(x.get("text") or "").strip():  # said, and the quote is really there
                    out.append({"level": x.get("level") if x.get("level") in ("high", "medium", "low") else "medium",
                                "text": str(x["text"]).strip()[:240], "evidence": ev})
        except Exception as e:  # the answers do not depend on this pass
            meta["error"] = f"{type(e).__name__}: {e}"
        store.log_step(run_id, "said", f'{src["id"]} · risks that were said', {"risks": [r["text"] for r in out], **meta})
        return src["id"], out[:6]

    def one(job):
        src, group = job
        if group is None:
            return risks(src)
        meta = {}
        user = (f'Source: {src["kind"].replace("_", " ")} "{src["name"]}"\n\n{_lines(src)}\n\nFields to fill from this source:\n'
                + "\n".join(cl.describe(f) for f in group) + "\n\nAnswer as JSON.")  # source first: shared, cacheable prefix
        try:
            answers = _clean_answers(llm.json_call(system, user, model=config.MODEL_READ, max_tokens=2500, meta=meta,
                                                   effort=config.EFFORT["read"]), comp, src, {f["id"] for f in group})
        except Exception as e:
            answers, meta["error"] = None, f"{type(e).__name__}: {e}"
        store.log_step(run_id, "read", f'{src["id"]} · {group[0]["segment"] if len(group) < len(everything) else "all fields"}',
                       {"answers": len(answers or {}), "unverified": sum(1 for a in (answers or {}).values() if not a["evidence"]), **meta})
        return src["id"], answers

    done = _pool(one, jobs)
    results = [r for r, (_, g) in zip(done, jobs) if g is not None]
    with visits.edit(vid) as s2:
        for (sid, found), (_, g) in zip(done, jobs):
            if g is None:
                s2["candidates"].setdefault("said", {})[sid] = found
        for src in s2["sources"]:
            mine = [a for sid, a in results if sid == src["id"]]
            if mine and all(a is not None for a in mine):  # a failed group leaves the source unread: the next run retries
                s2["candidates"]["text"][src["id"]] = {k: v for a in mine for k, v in a.items()}
                src["read"] = True
    failed = sum(1 for _, a in results if a is None)
    if failed and failed == len(results):
        raise RuntimeError("no text source could be read")
    return len(todo)


# ------------------------------------------------------------------ step 7 · audit every proposed answer
def verify(vid: str, run_id: int) -> str:
    """A second, sceptical look: does the cited evidence really support this answer to this question? Unsupported
    answers are dropped (the field stays missing, with the reason); weak ones go to a person."""
    st = visits.load(vid)
    comp = cl.compile_checklist(st["checklist"])
    srcs = {s["id"]: s for s in st["sources"]}
    todo = [(kind, owner, fid) for kind in ("photo", "text") for owner, found in st["candidates"][kind].items()
            for fid, c in found.items() if c["value"] is not None and not c.get("audited") and fid in comp["by_id"]]
    if not todo:
        return "0 new"

    def show(n: int, job) -> str:
        kind, owner, fid = job
        f, c = comp["by_id"][fid], st["candidates"][kind][owner][fid]
        if kind == "photo":
            a = st["photos"][owner]["analysis"]
            ev = (f'a photo. It shows: {a["shows"]} Observations: {"; ".join(a["observations"])}. Readable text: '
                  f'{json.dumps(a["readable"], ensure_ascii=False)}. Reason given: {c["evidence"][0]["note"]}')
        else:
            by_i, roles = {s["i"]: s for s in srcs[owner]["segments"]}, srcs[owner].get("roles") or {}
            parts = ["\n".join(f'{">>" if j == e["segment"] else "  "} [{j}] {by_i[j]["speaker"]} '
                               f'({(roles.get(by_i[j]["speaker"]) or {}).get("role", "unknown")}): {by_i[j]["text"]}'
                               for j in range(e["segment"] - 2, e["segment"] + 2) if j in by_i) for e in c["evidence"]]
            ev = ("lines of a " + srcs[owner]["kind"].replace("_", " ") + " (>> marks the cited line):\n" + "\n  --\n".join(parts)
                  ) if parts else "none: no quote could be found in the source"
        return (f'C{n} {cl.describe(f)}\n  proposed answer: {json.dumps(cl.display(f, c["value"]), ensure_ascii=False)} '
                f'(basis: {c["basis"]})\n  evidence: {ev}')

    numbered = list(enumerate(todo))

    def one(batch):
        meta = {}
        try:
            got = llm.json_call(_prompt("verify"), "\n\n".join(show(n, job) for n, job in batch) + "\n\nAudit each one as JSON.",
                                model=config.MODEL_AUDIT, max_tokens=1200, meta=meta, effort=config.EFFORT["audit"]).get("checks") or []
        except Exception as e:  # not audited now: audited on the next run
            got, meta["error"] = [], f"{type(e).__name__}: {e}"
        out = {str(x.get("id", "")).strip().upper(): x for x in got if isinstance(x, dict)}
        store.log_step(run_id, "verify", f"{len(batch)} answers", {
            "unsupported": [comp["by_id"][job[2]]["title"] for n, job in batch if (out.get(f"C{n}") or {}).get("verdict") == "unsupported"], **meta})
        return [(n, out.get(f"C{n}")) for n, _ in batch]

    verdicts = dict(x for res in _pool(one, [numbered[i:i + 10] for i in range(0, len(numbered), 10)]) for x in res)
    dropped = weak = fixes = 0
    with visits.edit(vid) as s2:
        for n, (kind, owner, fid) in numbered:
            c, v = s2["candidates"][kind][owner][fid], verdicts.get(n)
            if not v:
                continue
            c["audited"], why = True, str(v.get("why") or "").strip()[:200]
            fixed = cl.clean_value(comp["by_id"][fid], v.get("value")) if v.get("verdict") == "corrected" and kind == "text" else None
            if fixed is not None:  # the cited lines do answer the question, just not the way the reader put it
                c.update(value=fixed, confidence=min(c["confidence"], 0.75), note=f'{c["note"]} Corrected on a second look: {why}'.strip())
                fixes += 1
            elif v.get("verdict") in ("unsupported", "corrected"):
                c.update(value=None, note=f"Not filled: {why}")
                dropped += 1
            elif v.get("verdict") == "weak":
                c.update(confidence=min(c["confidence"], 0.5), note=f'{c["note"]} Double-check: {why}'.strip())
                weak += 1
    return f"{len(todo)} checked · {dropped} dropped · {fixes} corrected · {weak} to double-check"


# ------------------------------------------------------------------ step 8 · cross-check the sources
def _agree(f: dict, answers: list) -> object:
    """One value if the candidates are compatible, else None."""
    values = [a["value"] for a in answers]
    if all(cl.same(f, v, values[0]) for v in values):
        return values[0]
    if f["type"] == "Checkbox":  # one source saw only part of the picture
        biggest = max(values, key=len)
        return biggest if all(set(v) <= set(biggest) for v in values) else None
    if f["type"] == "Freetext":  # same fact, one written more fully (e.g. a meter number read out and photographed)
        flat = [re.sub(r"[^a-z0-9]", "", v.lower()) for v in values]
        longest = max(range(len(values)), key=lambda i: len(flat[i]))
        return values[longest] if all(x in flat[longest] for x in flat) else None
    return None


def _settle(f: dict, value, winners: list, note: str = "", losers: tuple = ()) -> dict:
    miss = 1.0
    for a in winners:
        miss *= 1 - a["confidence"]
    ev = ([e for a in winners for e in a["evidence"]]
          + [{**e, "superseded": True} for a in list(winners) + list(losers) for e in a["superseded"]]
          + [{**e, "superseded": True} for a in losers for e in a["evidence"]])
    ok = min(0.99, 1 - miss) >= MIN_ANSWER_CONF and any(a["evidence"] for a in winners)
    said = list(dict.fromkeys(n for n in [note] + [a["note"] for a in winners] if n))
    doubts = [n for n in said if "Double-check:" in n]  # doubts about one source: outweighed when the sources agree
    notes = " ".join([n for n in said if n not in doubts] + ([] if ok else doubts[:1]))
    return _item(f, value, "filled" if ok else "needs_human", min(0.99, 1 - miss), ev, notes)


def cross_check(vid: str, run_id: int) -> str:
    st = visits.load(vid)
    comp = cl.compile_checklist(st["checklist"])
    label = {"photo": "the photos", **{s["id"]: f'the {s["kind"].replace("_", " ")} "{s["name"]}"' for s in st["sources"]}}
    short = {s["id"]: {"transcript": "the conversation", "voice_note": "a voice note", "message": "a message"}[s["kind"]] for s in st["sources"]}
    decided, disputes, meta, asked = {}, [], {}, None
    for f in (f for g in cl.groups(comp) for f in g):
        if (st["items"].get(f["id"]) or {}).get("source") == "human":
            continue
        cands = [m[f["id"]] for kind in ("photo", "text") for m in st["candidates"][kind].values() if f["id"] in m]
        answers = [c for c in cands if c["value"] is not None]
        if not answers:  # nothing, or "asked but not answered": stays missing, with the reason
            decided[f["id"]] = _item(f, None, "missing", 0.0, [e for c in cands for e in c["evidence"]],
                                     " ".join(c["note"] for c in cands))
        elif (value := _agree(f, answers)) is not None:
            decided[f["id"]] = _settle(f, value, answers)
        elif (firm := [a for a in answers if a["origin"] != "photo" and a["basis"] in ("measured", "document")]) and (
                value := _agree(f, firm)) is not None and all(a["origin"] == "photo" for a in answers if a not in firm):
            # measured or read on site against a look at a photo: the measurement stands, the photo is shown as replaced
            decided[f["id"]] = _settle(f, value, firm, "Measured on site; a photo alone suggested otherwise.",
                                       tuple(a for a in answers if a not in firm))
        else:
            disputes.append((f, answers))
    verdicts = {}
    if disputes:
        def case(f, answers):
            rows = [f'  - from {a.get("label") or label[a["origin"]]}: {json.dumps(cl.display(f, a["value"]))} (basis {a["basis"]}, confidence '
                    f'{a["confidence"]}). Evidence: ' + "; ".join(e.get("quote") or e.get("note") or "" for e in a["evidence"])[:500]
                    + (f' Note: {a["note"]}' if a["note"] else "") for a in answers]
            return cl.describe(f) + "\n" + "\n".join(rows)
        cases = "\n\n".join(case(f, a) for f, a in disputes)
        asked = _key(cases)
        if (st.get("referee") or {}).get("key") == asked:  # same disagreements as last time: same decisions
            verdicts = st["referee"]["verdicts"]
        else:
            try:
                got = llm.json_call(_prompt("referee"), cases + "\n\nDecide as JSON.", model=config.MODEL_JUDGE, max_tokens=1500, meta=meta,
                                    effort=config.EFFORT["judge"]).get("decisions") or []
                verdicts = {str(d.get("field", "")).strip().upper(): d for d in got if isinstance(d, dict)}
            except Exception as e:  # no referee: every dispute stays a conflict for the human
                meta["error"] = f"{type(e).__name__}: {e}"
    for f, answers in disputes:
        d = verdicts.get(f["alias"]) or {}
        best = max(answers, key=lambda a: a["confidence"])
        value = cl.clean_value(f, d.get("value"))
        backed = [a for a in answers if value is not None and (cl.same(f, a["value"], value) or f["type"] == "Freetext")]
        if not backed:  # the referee may not invent a value no source supports
            value, backed = best["value"], [best]
        why = str(d.get("why") or "The sources disagree.")[:300]
        said = [e.get("role") for a in answers if a["origin"] != "photo" for e in a["evidence"]]
        photo_vs_said = (f["type"] in cl.CHOICE and bool(said) and "consultant" not in said
                         and any(a["origin"] == "photo" and a["confidence"] >= SURE_PHOTO for a in answers))
        if d.get("verdict") == "resolved" and not photo_vs_said:
            decided[f["id"]] = _settle(f, value, backed, why, tuple(a for a in answers if a not in backed))
        else:  # a confident photo against what the customer said always goes to a person, with both sides
            options = []  # one entry per distinct answer, with everyone who supports it
            for a in answers:
                who = a.get("label") or short[a["origin"]]
                same = next((o for o in options if cl.same(f, o["value"], a["value"])), None)
                if same:
                    same.update({"from": f'{same["from"]}, {who}', "confidence": max(same["confidence"], a["confidence"])})
                else:
                    options.append(same := {"value": a["value"], "display": cl.display(f, a["value"]), "from": who,
                                            "confidence": a["confidence"], "photos": []})
                same["photos"] += [e["photo"] for e in a["evidence"] if e["type"] == "photo" and e["photo"] not in same["photos"]]
            decided[f["id"]] = {**_settle(f, value, answers, why), "status": "conflict", "alternatives": options}
    with visits.edit(vid) as s2:
        if asked and "error" not in meta:
            s2["referee"] = {"key": asked, "verdicts": verdicts}
        for fid, item in decided.items():
            if (s2["items"].get(fid) or {}).get("source") != "human":
                s2["items"][fid] = item
    store.log_step(run_id, "cross", "cross-check", {"fields": len(decided), "disagreements": [f["title"] for f, _ in disputes], **meta})
    return f"{len(disputes)} disagreement(s)"


# ------------------------------------------------------------------ step 8b · does a photo show something else than was said?
SAID = {"transcript": "the conversation", "voice_note": "a voice note", "message": "a message from the homeowner"}


def contradictions(vid: str, run_id: int) -> int:
    """Answers that rest only on what someone said are held against what the photos show. A contradiction is
    never settled here: the field becomes a conflict with both sides, for a person to decide."""
    st = visits.load(vid)
    comp = cl.compile_checklist(st["checklist"])
    everyone = [st["photos"][i] for i in st["photo_order"]]
    pics = [{"photo": p["alias"], "subject": a["subject"], "observations": a["observations"], "readable": a["readable"]}
            for p in everyone for a in [p["analysis"] or {}] if a.get("usable") and (a.get("observations") or a.get("readable"))]
    said = {}
    for f in (f for g in cl.groups(comp) for f in g):
        it = st["items"].get(f["id"]) or {}
        ev = [e for e in it.get("evidence", []) if not e.get("superseded")]
        if it.get("source") != "human" and it.get("value") is not None and it.get("status") != "conflict" and ev and all(
                e["type"] in SAID for e in ev):
            said[f["alias"]] = (f, it, ev)
    if not pics or not said:
        return 0
    cases = "\n".join(f'{cl.describe(f)}\n    answer: {json.dumps(it["display"], ensure_ascii=False)}, based on: '
                      + " / ".join(json.dumps(e.get("quote", ""), ensure_ascii=False) for e in ev)[:400] for f, it, ev in said.values())
    key, cached, meta = _key([cases, pics]), st.get("contra") or {}, {}
    if cached.get("key") == key:
        found = cached["found"]
    else:
        try:
            found = llm.json_call(_prompt("contradictions"), "Answers from what was said:\n" + cases + "\n\nPhotos:\n" + "\n".join(
                json.dumps(p, ensure_ascii=False) for p in pics) + "\n\nReply as JSON.", model=config.MODEL_JUDGE, max_tokens=700, meta=meta,
                effort=config.EFFORT["judge"]).get("contradictions") or []
        except Exception as e:  # not checked this time; checked again on the next run
            store.log_step(run_id, "contradictions", "photos against what was said", {"error": f"{type(e).__name__}: {e}"})
            return 0
        found = [x for x in found if isinstance(x, dict)]
        with visits.edit(vid) as s2:
            s2["contra"] = {"key": key, "found": found}
    by_alias, hits = {p["alias"]: p["id"] for p in everyone}, {}
    for x in found:
        alias, pid = str(x.get("field", "")).strip().upper(), by_alias.get(str(x.get("photo", "")).strip().upper())
        if alias not in said or not pid or alias in hits:
            continue
        f, it, ev = said[alias]
        shows, value = str(x.get("shows") or "something else").strip()[:160], cl.clean_value(f, x.get("value"))
        options = [{"value": it["value"], "display": it["display"], "from": SAID[ev[0]["type"]], "confidence": it["confidence"], "photos": []}]
        if value is not None and not cl.same(f, value, it["value"]):
            options.append({"value": value, "display": cl.display(f, value), "from": f'photo {x["photo"].upper()}', "confidence": 0.7, "photos": [pid]})
        hits[alias] = {**it, "status": "conflict", "alternatives": options,
                       "note": f'Photo {str(x["photo"]).upper()} shows {shows}. That does not fit what was said.',
                       "evidence": it["evidence"] + [{"type": "photo", "photo": pid, "note": shows}]}
    with visits.edit(vid) as s2:
        for alias, item in hits.items():
            fid = said[alias][0]["id"]
            if (s2["items"].get(fid) or {}).get("source") != "human":
                s2["items"][fid] = item
    store.log_step(run_id, "contradictions", "photos against what was said",
                   {"checked": len(said), "found": [said[a][0]["title"] for a in hits], **meta})
    return len(hits)


# ------------------------------------------------------------------ step 9 · flags for the planner
def assess(vid: str, run_id: int) -> str:
    st = visits.load(vid)
    comp = cl.compile_checklist(st["checklist"])
    everyone = [st["photos"][i] for i in st["photo_order"]]
    pics = [{"photo": p["alias"], "subject": a["subject"], "risks": a["risks"], "hidden": a["hidden"], "observations": a["observations"][:6]}
            for p in everyone for a in [p["analysis"] or {}] if a.get("risks") or a.get("hidden") or a.get("observations")]
    answers = [{"field": f["alias"], "question": f["title"], "answer": it["display"], "status": it["status"], "note": it["note"]}
               for f in comp["fields"] if f["type"] in ("Radio", "Checkbox", "Freetext")
               for it in [st["items"].get(f["id"]) or {}] if it.get("display") or it.get("note")]
    heard = [r for found in (st["candidates"].get("said") or {}).values() for r in found]
    said = [{"said": f"Q{i + 1}", "level": r["level"], "what": r["text"], "quote": r["evidence"][0]["quote"]} for i, r in enumerate(heard)]
    key = _key([pics, answers, said])
    if st.get("risk_key") == key:
        return "unchanged"
    flags, meta = [], {}
    if pics or answers or said:
        data = llm.json_call(_prompt("flags"), "Photos:\n" + "\n".join(json.dumps(p, ensure_ascii=False) for p in pics) + "\n\nAnswers:\n"
                             + "\n".join(json.dumps(a, ensure_ascii=False) for a in answers) + "\n\nSaid during the visit:\n"
                             + ("\n".join(json.dumps(q, ensure_ascii=False) for q in said) or "(nothing)") + "\n\nList the flags as JSON.",
                             model=config.MODEL_JUDGE, max_tokens=1200, meta=meta, effort=config.EFFORT["judge"])
        by_alias = {p["alias"]: p["id"] for p in everyone}
        for x in data.get("flags") or []:
            if not isinstance(x, dict) or not str(x.get("text") or "").strip():
                continue
            pids = [by_alias[a] for a in _strs(x.get("photos")) if a in by_alias]
            fids = [comp["by_alias"][a.upper()]["id"] for a in _strs(x.get("fields")) if a.upper() in comp["by_alias"]]
            quotes = [heard[int(q[1:]) - 1]["evidence"][0] for q in _strs(x.get("said"))
                      if re.fullmatch(r"Q\d+", q) and 0 < int(q[1:]) <= len(heard)]
            if pids or fids or quotes:  # no flag without evidence
                flags.append({"level": x.get("level") if x.get("level") in LEVELS else "medium", "kind": "risk",
                              "text": str(x["text"]).strip()[:300], "photos": pids, "fields": fids, "quotes": quotes})
    with visits.edit(vid) as s2:
        s2["risk_flags"], s2["risk_key"] = flags[:8], key
    store.log_step(run_id, "flags", "risks for the planner", {"flags": [x["text"] for x in flags[:8]], **meta})
    return f"{len(flags[:8])} flag(s)"


LEVELS = {"high": 0, "medium": 1, "low": 2}
# Words a photo's quality issues are written in, per kind of problem. Generic image vocabulary, not tied to a checklist.
QUALITY = {"reflection": ("glare", "reflect"), "brightness": ("dark", "bright", "exposed"), "sharpness": ("blur", "focus", "sharp"),
           "obstruction": ("finger", "object", "shadow", "hand", "foot", "strap", "obstruct"), "framing": ("cut off", "too far", "cropped")}


def photo_quality(vid: str, run_id: int | None) -> str:
    """The checklist's own photo-quality check. A model only says which fields are such a check and what each
    option requires (once per checklist); whether the photos pass is decided here from each photo's issues."""
    st = visits.load(vid)
    comp = cl.compile_checklist(st["checklist"])
    boxes = [f for f in comp["fields"] if f["type"] == "Checkbox"]
    everyone = [st["photos"][i] for i in st["photo_order"]]
    if not boxes or not everyone:
        return "nothing to check"
    key, cached, meta = _key([cl.describe(f) for f in boxes]), st.get("quality_map") or {}, {}
    if cached.get("key") == key:
        mapping = cached["map"]
    elif run_id is None:  # outside a run (a photo was moved): only with the mapping we already have
        return "not checked"
    else:
        try:
            got = llm.json_call(_prompt("quality"), "\n".join(cl.describe(f) for f in boxes) + "\n\nReply as JSON.",
                                model=config.MODEL_FAST, max_tokens=500, meta=meta, effort=config.EFFORT["fast"]).get("fields") or []
        except Exception as e:  # the quality item stays open; everything else is unaffected
            store.log_step(run_id, "quality", "photo quality check", {"error": f"{type(e).__name__}: {e}"})
            return "not checked"
        mapping = {}
        for x in got if isinstance(got, list) else []:
            f = comp["by_alias"].get(str(x.get("field", "")).strip().upper()) if isinstance(x, dict) else None
            if f and f["type"] == "Checkbox":
                opts = {cl._option(f, o.get("option")): o.get("requires") for o in x.get("options") or [] if isinstance(o, dict)}
                mapping[f["id"]] = {k: (v if v in QUALITY or v == "angles" else "other") for k, v in opts.items() if k}
    done = {}
    for f in boxes:
        needs = mapping.get(f["id"])
        if not needs or (st["items"].get(f["id"]) or {}).get("source") == "human":
            continue
        slots = [s["id"] for g in comp["fields"] if g["type"] == "Image" and g["group"] == f["group"] for s in g["slots"]] or [
            s["id"] for g in comp["fields"] if g["type"] == "Image" and g["block"] == f["block"] for s in g["slots"]]
        placed = {sid: pids for it in st["items"].values() if isinstance(it.get("value"), dict)
                  for sid, pids in it["value"].items() if sid in slots}
        scope = [st["photos"][i] for i in dict.fromkeys(i for pids in placed.values() for i in pids)]
        if not scope:  # no photos in this part of the checklist: nothing to confirm, so it stays open
            done[f["id"]] = _item(f, None, "missing", 0.0, [],
                                  "No photos in this part of the checklist yet, so their quality cannot be checked.")
            continue
        ticked, problems = [], []
        for o in f["options"]:
            req = needs.get(o["id"], "other")
            if req == "angles":
                ok = any(len([i for i in pids if not st["photos"][i]["duplicate_of"]]) > 1 for pids in placed.values())
                bad = [] if ok else ["only one photo per subject"]
            elif req in QUALITY:
                bad = [f'{p["alias"]} ({i})' for p in scope for i in (p["analysis"] or {}).get("issues", [])
                       if any(w in i.lower() for w in QUALITY[req])]
            else:
                bad = ["cannot be checked automatically"]
            if bad:
                problems.append(f'{o["text"]}: {", ".join(dict.fromkeys(bad))}')
            else:
                ticked.append(o["id"])
        ev = [{"type": "photo", "photo": p["id"],
               "note": ", ".join((p["analysis"] or {}).get("issues", [])) or "no quality problem found"} for p in scope]
        note = ("Not ticked: " + "; ".join(problems) + ". Retake those photos or tick it yourself.") if problems else ""
        done[f["id"]] = _item(f, ticked or None, "needs_human" if problems else "filled", 0.85, ev, note)
    with visits.edit(vid) as s2:
        s2["quality_map"] = {"key": key, "map": mapping}
        for fid, item in done.items():
            if (s2["items"].get(fid) or {}).get("source") != "human":
                s2["items"][fid] = item
    if run_id is not None:
        store.log_step(run_id, "quality", "photo quality check", {"fields": len(done), **meta})
    return f"{len(done)} checked"


def finalise(vid: str) -> None:
    """Code only: hidden fields, counts, gaps, and the flags that follow from statuses."""
    with visits.edit(vid) as st:
        comp = cl.compile_checklist(st["checklist"])
        for f in comp["fields"]:
            if f["fillable"] and f["id"] not in st["items"]:
                st["items"][f["id"]] = _item(f, None, "missing", 0.0)
        hidden = cl.hidden_fields(comp, st["items"])
        flags, gaps, counts = list(st.get("risk_flags") or []), [], defaultdict(int)
        for f in comp["fields"]:
            if not f["fillable"] or f["id"] in hidden:
                continue
            it = st["items"][f["id"]]
            it["required"] = f["required"]
            counts[it["status"]] += 1
            if it["status"] == "conflict":
                flags.append({"level": "medium", "kind": "conflict", "text": f'Sources disagree on "{f["title"]}". {it["note"]}'.strip(),
                              "photos": [e["photo"] for e in it["evidence"] if e["type"] == "photo"], "fields": [f["id"]]})
            if it["status"] == "missing" and (f["required"] or it["evidence"] or it["note"]):
                gaps.append({"field": f["id"], "title": f["title"], "segment": f["segment"], "required": f["required"],
                             "kind": "photo" if f["type"] == "Image" else "answer", "note": it["note"]})
        bad = [p for p in (st["photos"][i] for i in st["photo_order"]) if p["analysis"] and not p["analysis"]["usable"]]
        if bad:
            why = ", ".join(dict.fromkeys(i for p in bad for i in p["analysis"]["issues"])) or "not recognisable"
            flags.append({"level": "low", "kind": "quality", "text": f"{len(bad)} photo(s) are hard to use ({why}). Retake if possible.",
                          "photos": [p["id"] for p in bad], "fields": []})
        # usable photos that still cannot be read well (glare on a display, blur): retake before leaving, not later
        weak = [p for p in (st["photos"][i] for i in st["photo_order"]) if p["analysis"] and p["analysis"]["usable"]
                and not p.get("duplicate_of") and any(w in i.lower() for i in p["analysis"]["issues"]
                                                      for k in ("reflection", "sharpness") for w in QUALITY[k])]
        if weak:
            flags.append({"level": "low", "kind": "quality",
                          "text": "Retake before you leave: " + "; ".join(
                              f'{p["analysis"].get("subject") or p["alias"]} ({", ".join(p["analysis"]["issues"])})' for p in weak[:4]) + ".",
                          "photos": [p["id"] for p in weak], "fields": []})
        st["hidden"], st["gaps"], st["counts"] = sorted(hidden), gaps, dict(counts)
        st["flags"] = sorted(flags, key=lambda x: LEVELS.get(x["level"], 3))


# ------------------------------------------------------------------ run everything that is new
def check_photos(vid: str, trigger: str) -> None:
    """While capturing: read the new photos and sort them into their slots. No answers, no flags."""
    with llm.span("check-photos", as_type="chain", session_id=vid, tags=["visit", trigger]):
        _check_photos(vid, trigger)


def _check_photos(vid: str, trigger: str) -> None:
    run_id = store.new_run(f'Check the photos of "{visits.load(vid)["name"]}"', trigger, role="pipeline")
    with visits.edit(vid) as s:
        s.update(stage="checking", error=None)
        s.setdefault("runs", []).append(run_id)
    try:
        if not config.DRY_RUN:
            llm.check_budget()
            store.log_step(run_id, "photos", "Reading the photos", {"new": read_photos(vid, run_id)})
        sort_photos(vid)
        store.end_run(run_id, "done", "photos sorted")
    except Exception as e:
        store.log_step(run_id, "error", type(e).__name__, str(e))
        store.end_run(run_id, "error", str(e))
        with visits.edit(vid) as s:
            s["error"] = str(e) if isinstance(e, llm.BudgetExceeded) else f"{type(e).__name__}: {e}"
    finally:
        with visits.edit(vid) as s:
            s["stage"] = "idle"


def run(vid: str, trigger: str = "manual") -> None:
    with _running[vid], llm.span("visit-run", as_type="chain", session_id=vid, tags=["visit", trigger],
                                 input={"visit": vid, "trigger": trigger}):
        _run(vid, trigger)
    llm.flush()


def _run(vid: str, trigger: str) -> None:
    if True:  # one run per visit at a time; later requests wait and then find only what is new
        kind = _want.pop(vid, "full")
        st = visits.load(vid)
        if not st["photo_order"] and not st["sources"]:  # nothing to read: an empty visit stays untouched
            return
        if kind == "photos" and not st.get("ran", bool(st.get("counts"))):  # once filled, a new photo updates all of it
            return check_photos(vid, trigger)
        run_id, t0, fresh = store.new_run(f'Fill the checklist for "{st["name"]}"', trigger, role="pipeline"), time.time(), [0]
        with visits.edit(vid) as s:
            s.update(stage="running", run_id=run_id, progress=[], error=None, trace_url=llm.trace_url())
            s.setdefault("runs", []).append(run_id)
        try:
            if config.DRY_RUN:
                raise RuntimeError("No API key: put OPENAI_API_KEY in .env and restart.")
            llm.check_budget()

            def photo_branch():
                with _step(vid, run_id, "photos", "Reading the photos") as info:
                    n = read_photos(vid, run_id)
                    fresh[0] += n
                    info["detail"] = f"{n} new"
                with _step(vid, run_id, "sort", "Sorting photos into slots"):
                    sort_photos(vid)

            def text_branch():
                with _step(vid, run_id, "speakers", "Who is speaking") as info:
                    info["detail"] = f"{identify_speakers(vid, run_id)} new"
                with _step(vid, run_id, "read", "Reading the conversation") as info:
                    n = read_sources(vid, run_id)
                    fresh[0] += n
                    info["detail"] = f"{n} new"

            with ThreadPoolExecutor(max_workers=2) as ex:  # photos and conversation do not depend on each other
                for job in [ex.submit(llm.in_context(photo_branch)), ex.submit(llm.in_context(text_branch))]:
                    job.result()
            with _step(vid, run_id, "verify", "Checking every answer against its evidence") as info:
                info["detail"] = verify(vid, run_id)
            with _step(vid, run_id, "cross", "Cross-checking photos and conversation") as info:
                info["detail"] = cross_check(vid, run_id)
                clash = contradictions(vid, run_id)
                if clash:
                    info["detail"] += f" · {clash} photo against what was said"
            photo_quality(vid, run_id)
            finalise(vid)
            with _step(vid, run_id, "flags", "Checking for risks") as info:
                info["detail"] = assess(vid, run_id)
            finalise(vid)
            with visits.edit(vid) as s:
                s["stage"], s["ran"] = "done", True
                summary = json.dumps(s.get("counts", {}))
                if fresh[0] and fresh[0] >= (s.get("story") or {}).get("new", 0):  # the run that read the most: shown in the page
                    s["story"] = {"new": fresh[0], "seconds": round(time.time() - t0, 1), "steps": [dict(p) for p in s["progress"]]}
            store.end_run(run_id, "done", summary)
        except Exception as e:
            with visits.edit(vid) as s:
                s.update(stage="error", error=str(e) if isinstance(e, llm.BudgetExceeded) else f"{type(e).__name__}: {e}")
            store.log_step(run_id, "error", type(e).__name__, str(e))
            store.end_run(run_id, "error", str(e))


# ------------------------------------------------------------------ the user refines
def set_item(vid: str, item_id: str, value, said: str | None = None, na: bool = False) -> None:
    """A human answer: it wins over every source and is never overwritten. value=None hands the field back;
    na=True marks it not applicable (the checklist allows that instead of an answer)."""
    with visits.edit(vid) as st:
        f = cl.compile_checklist(st["checklist"])["by_id"].get(item_id)
        if not f or not f["fillable"] or (f["type"] == "Image" and not na and value is not None):
            raise KeyError(item_id)
        old = st["items"].get(item_id) or {}
        before = old.get("before") if old.get("source") == "human" else {k: old.get(k) for k in ("display", "status", "note")}
        if na:
            st["items"][item_id] = {**_item(f, None, "filled", 1.0, [{"type": "human", "note": "Marked not applicable", "at": store.now()}]),
                                    "display": "Not applicable", "source": "human", "na": True, "before": before}
        elif value is None:
            st["items"].pop(item_id, None)
            return
        else:
            clean = cl.clean_value(f, value)
            if clean is None:
                raise ValueError("that value does not fit this field")
            how = f'Corrected by voice: "{said}"' if said else "Set by you"
            st["items"][item_id] = {**_item(f, clean, "filled", 1.0, [{"type": "human", "note": how, "at": store.now()}]),
                                    "source": "human", "before": before}
    if f["type"] == "Image":
        sort_photos(vid)
    finalise(vid)


def pin_photo(vid: str, photo_id: str, slot_ids: list | None) -> None:
    """The user places a photo into slots ([] = belongs nowhere, None = let the pipeline decide again)."""
    with visits.edit(vid) as st:
        if photo_id not in st["photos"]:
            raise KeyError(photo_id)
        known = {s["id"] for _, s in cl.compile_checklist(st["checklist"])["slots"].values()}
        if slot_ids is None:
            st.setdefault("pins", {}).pop(photo_id, None)
        else:
            st.setdefault("pins", {})[photo_id] = [s for s in slot_ids if s in known]
        ran = st.get("ran", True)
    sort_photos(vid)
    if ran:  # while capturing there are no answers yet to recount
        photo_quality(vid, None)  # the checklist's photo-quality item follows the photos
        finalise(vid)


def export(vid: str) -> dict:
    """The filled checklist as one JSON document, in the shape the brief suggests: per item its value, status,
    confidence and evidence, plus the flags. Readable on its own: options and photos by name, not by internal id.
    The checklist's own ids are kept as keys so the result can be written back."""
    st = visits.load(vid)
    comp = cl.compile_checklist(st["checklist"])
    hidden = cl.hidden_fields(comp, st["items"])
    file = lambda pid: st["photos"][pid]["name"] if pid in st["photos"] else pid  # noqa: E731
    kinds = {s["id"]: s for s in st["sources"]}

    def proof(e: dict) -> dict:
        if e["type"] == "photo":
            out = {"type": "photo", "file": file(e["photo"]), "note": e.get("note", "")}
        elif e["type"] == "human":
            out = {"type": "human", "note": e.get("note", ""), "at": e.get("at")}
        else:
            out = {"type": e["type"], "source": (kinds.get(e.get("source")) or {}).get("name", ""), "segment": e.get("segment"),
                   "time_seconds": e.get("t"), "speaker": e.get("speaker"), "role": e.get("role"), "quote": e.get("quote", "")}
        return {**out, "overruled": True} if e.get("superseded") else out

    items = {}
    for f in comp["fields"]:
        if not f["fillable"] or f["id"] in hidden:
            continue
        it = st["items"].get(f["id"]) or _item(f, None, "missing", 0.0)
        raw = it.get("value")
        if f["type"] == "Image":
            value = {s["title"]: [file(p) for p in (raw or {}).get(s["id"], [])] for s in f["slots"]}
        elif f["type"] == "Checkbox":
            value = [o["text"] for o in f["options"] if o["id"] in (raw or [])]
        elif f["type"] == "Radio":
            value = next((o["text"] for o in f["options"] if o["id"] == raw), None)
        else:
            value = raw
        row = {"question": f["title"], "block": f["block"], "segment": f["segment"], "type": f["type"], "required": f["required"],
               "value": "Not applicable" if it.get("na") else value, "status": it["status"], "confidence": it.get("confidence", 0.0),
               "answered_by": "human" if it.get("source") == "human" else "copilot" if raw not in (None, "", [], {}) else None,
               "evidence": [proof(e) for e in it.get("evidence", [])], "note": it.get("note", "")}
        if f["type"] in cl.CHOICE:
            row["options"] = [o["text"] for o in f["options"]]
        if it.get("alternatives"):
            row["alternatives"] = [{"value": a["display"], "says": a["from"], "photos": [file(p) for p in a.get("photos", [])]}
                                   for a in it["alternatives"]]
        items[f["id"]] = row
    title = {f["id"]: f["title"] for f in comp["fields"]}
    flags = [{"level": x["level"], "kind": x.get("kind", "risk"), "text": x["text"], "photos": [file(p) for p in x.get("photos", [])],
              "items": [title[i] for i in x.get("fields", []) if i in title],
              "said": [{"quote": q.get("quote", ""), "role": q.get("role"), "segment": q.get("segment")} for q in x.get("quotes", [])]}
             for x in st.get("flags", [])]
    signatures = [f["title"] for f in comp["fields"] if f["type"] == "Signature"]
    return {"visit": st["name"], "checklist": comp["name"] or "", "exported": store.now(), "summary": st.get("counts", {}),
            "items": items, "flags": flags, "left_for_a_person_to_sign": signatures,
            "photos": [{"file": p["name"], "shows": (p["analysis"] or {}).get("subject", ""), "quality_issues": (p["analysis"] or {}).get("issues", [])}
                       for p in (st["photos"][i] for i in st["photo_order"])]}


def rebuild(vid: str, trigger: str = "removed") -> str:
    """After something was removed: answers, photo slots and flags are worked out again from what is left.
    Nothing is read again, so this is quick; human answers stay."""
    st = visits.load(vid)
    if not st["photo_order"] and not st["sources"]:  # nothing left: back to an empty checklist
        with visits.edit(vid) as s:
            s["items"] = {k: v for k, v in s["items"].items() if v.get("source") == "human"}
            s.update(flags=[], risk_flags=[], counts={}, gaps=[], ran=False, story=None, risk_key=None, contra=None, referee=None)
        return "empty"
    if st.get("ran"):
        sort_photos(vid)  # the photo slots are right at once; the answers follow in the background
        finalise(vid)
        with visits.edit(vid) as s:
            s["stage"] = "running"
        request(vid, trigger)
        return "updating"
    sort_photos(vid)  # still capturing: only the photo list changes
    return "sorted"


def undo_last(vid: str) -> dict | None:
    """Take back the last thing that was said or typed: the fields it changed get their old answers back, and the
    note is removed as if it had never been said."""
    with visits.edit(vid) as st:
        last = st.pop("undo", None)
        if not last:
            return None
        for fid, old in (last.get("items") or {}).items():
            if old is None:
                st["items"].pop(fid, None)
            else:
                st["items"][fid] = old
        sid = last.get("source")
        st["sources"] = [s for s in st["sources"] if s["id"] != sid]
        for kind in ("text", "said"):
            (st["candidates"].get(kind) or {}).pop(sid, None)
        ran = st.get("ran")
    if ran:
        finalise(vid)
    return last


# ------------------------------------------------------------------ ask the homeowner for what is missing
def open_points(vid: str) -> dict:
    """What is still missing and a homeowner could supply: photos for empty required slots, and unanswered questions."""
    st = visits.load(vid)
    comp = cl.compile_checklist(st["checklist"])
    hidden, shots, asks = cl.hidden_fields(comp, st["items"]), [], []
    for f in comp["fields"]:
        it = st["items"].get(f["id"]) or {}
        if not f["fillable"] or f["id"] in hidden or it.get("na") or it.get("status") not in (None, "missing"):
            continue
        if f["type"] == "Image":
            shots += [{"photo": s["title"], "hint": " ".join(f'{f["description"]} {s["description"]}'.split())[:200]}
                      for s in f["slots"] if s["required"] and not (it.get("value") or {}).get(s["id"])]
        elif f["required"] or it.get("evidence"):  # required, or asked on site and put off
            asks.append({"question": f["title"], "hint": " ".join(f["description"].split())[:200],
                         "choices": [o["text"] for o in f.get("options", [])], "why open": it.get("note", "")[:200]})
    return {"photos": shots, "questions": asks}


def ask_draft(vid: str) -> dict:
    """The message to the homeowner, in a homeowner's words. Only a draft: a person reads it and sends it."""
    points = open_points(vid)
    if not points["photos"] and not points["questions"]:
        return {"message": "", "left_out": [], **points}
    meta = {}
    data = llm.json_call(_prompt("ask"), json.dumps(points, ensure_ascii=False, indent=1) + "\n\nWrite the message as JSON.",
                         model=config.MODEL_FAST, max_tokens=900, meta=meta, effort=config.EFFORT["fast"])
    return {"message": str(data.get("message") or "").strip(), "left_out": _strs(data.get("left_out"), 20), **points, **meta}


# ------------------------------------------------------------------ voice: a correction or a note
def hear(vid: str, text: str, run_id: int | None = None, focus: str | None = None) -> dict:
    """What the consultant said on site. Clear statements change fields at once (one small call); anything
    else about the home is kept as a voice note and read by the normal pipeline. Returns what happened.
    focus: the field the consultant is looking at while speaking. A bare answer ("35225", "not sure") belongs there."""
    st = visits.load(vid)
    comp = cl.compile_checklist(st["checklist"])
    fields = [f for g in cl.groups(comp) for f in g if f["id"] not in (st.get("hidden") or [])]
    now = "\n".join(f'{cl.describe(f)}\n    now: {json.dumps((st["items"].get(f["id"]) or {}).get("display") or "")}' for f in fields)
    at = next((f for f in fields if f["id"] == focus), None)
    said, meta, changed = text.strip().strip(".!?,;").strip(), {}, []
    if at and at["type"] in cl.CHOICE and cl.clean_value(at, said) is not None:  # an option, said as it is written: no model needed
        data = {"changes": [{"field": at["alias"], "value": [said]}], "keep_as_note": False}
    else:
        looking = (f'The consultant is looking at this field while speaking: {at["alias"]} "{at["title"]}". If what was said can be '
                   f'the answer to it, it is the answer to it.\n\n') if at else "The consultant is not looking at a particular field.\n\n"
        try:
            data = llm.json_call(_prompt("voice"), f"Said: {json.dumps(text)}\n\n{looking}Fields:\n{now}\n\nReply as JSON.",
                                 model=config.MODEL_VOICE, max_tokens=700, meta=meta, effort=config.EFFORT["fast"])
        except Exception as e:  # if the router fails, nothing is lost: the words are kept as a note
            data, meta["error"] = {"keep_as_note": True}, f"{type(e).__name__}: {e}"
    was = {}  # what each changed field held before, so that this can be taken back
    for c in data.get("changes") or []:
        f = comp["by_alias"].get(str(c.get("field", "")).strip().upper()) if isinstance(c, dict) else None
        if f and f["type"] != "Image" and cl.clean_value(f, c.get("value")) is not None:
            was.setdefault(f["id"], st["items"].get(f["id"]))
            set_item(vid, f["id"], c.get("value"), said=text)
            changed.append({"field": f["id"], "title": f["title"], "display": cl.display(f, cl.clean_value(f, c.get("value")))})
    note = bool(data.get("keep_as_note"))  # facts no field took directly are read like any other source
    if not changed and not note:  # nothing in it for the checklist (a question, a slip, someone else talking): nothing is kept
        return {"text": text, "changed": [], "kept_as_note": False, "reply": "Nothing changed. I did not hear an answer in that."}
    src = visits.add_source(vid, "voice_note", "Voice note", [{"speaker": "Consultant", "text": text}])
    with visits.edit(vid) as s:
        s["undo"] = {"said": text, "items": was, "source": src["id"]}
        if not note:  # fully applied: keep it on record, do not read it again
            mine = next(x for x in s["sources"] if x["id"] == src["id"])
            mine["read"], mine["roles"] = True, {"Consultant": {"role": "consultant", "name": ""}}
    if run_id is None:
        run_id = store.new_run(f'Voice input for "{st["name"]}"', "voice", role="pipeline")
        with visits.edit(vid) as s:
            s.setdefault("runs", []).append(run_id)
        store.log_step(run_id, "voice", "heard", {"said": text, "changed": [c["title"] for c in changed], "kept_as_note": note, **meta})
        store.end_run(run_id, "done", f"{len(changed)} field(s) changed")
    reply = ("Updated " + "; ".join(f'{c["title"]}: {c["display"]}' for c in changed) + ".") if changed else "Noted. Reading it now."
    return {"text": text, "changed": changed, "kept_as_note": note, "reply": reply}
