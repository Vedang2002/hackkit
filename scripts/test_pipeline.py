"""Offline test of the site-visit pipeline with a scripted model: no API key, no network. `kit check` runs it.

It plants the traps the real data contains: a changed answer, a photo that contradicts the homeowner, a question
that was never answered, a quote that is not in the transcript, a played-back video, a photo that fits no slot.
"""
import io
import time
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
tmp = Path(os.environ.get("TEST_DIR") or tempfile.mkdtemp())  # TEST_DIR keeps the result, e.g. to look at it in the page
os.environ.update({"DB_PATH": str(tmp / "t.db"), "DATA_DIR": str(tmp / "data"), "VISITS_DIR": str(tmp / "visits"),
                   "PIPELINE_WORKERS": "1"})

from PIL import Image  # noqa: E402

from app import checklist as cl  # noqa: E402
from app import config, llm, photos, pipeline, store, visits  # noqa: E402

config.DRY_RUN = False
store.init()
NL = chr(10)
calls = {"photo": 0, "roles": 0, "conversation": 0, "photo_ask": 0, "verify": 0, "referee": 0, "flags": 0}
CONTRA = []  # what the "photos against what was said" step answers
ASK = [  # which fields each usable photo answers itself (the cat photo is unusable: its answer must be ignored)
    [{"field": "F16", "value": ["Yes"], "confidence": 0.8, "why": "screw fuses on a wooden board"},
     {"field": "F03", "value": ["As soon as possible"], "confidence": 0.9, "why": "?"},   # a photo cannot know this: the audit drops it
     {"field": "F13", "value": ["Thatch"], "confidence": 0.9}],                           # no such option
    [{"field": "F18", "value": ["Hot water storage tank"], "confidence": 0.8, "why": "tank visible"}],
    [{"field": "F13", "value": ["Frankfurt pan tile"], "confidence": 0.9, "why": "double-roll concrete tile"}],
]

PHOTOS = [
    {"subject": "open meter cabinet, old", "slots": [{"slot": "S05", "confidence": 0.9, "why": "open cabinet"}],
     "observations": ["screw-in fuses on a wooden board"], "risks": [{"level": "high", "text": "old cabinet"}],
     "hidden": ["main fuse rating: cover closed"], "usable": True},
    {"subject": "boiler with tank", "slots": [{"slot": "S07", "confidence": 0.8, "why": "heating system"}],
     "observations": ["hot water tank next to the boiler"], "quality_issues": ["too dark"], "usable": True},
    {"subject": "a cat", "slots": [{"slot": "S99", "confidence": 0.9, "why": "?"}, {"slot": "S02", "confidence": 0.2, "why": "?"}],
     "observations": ["a cat on a sofa"], "usable": False},
    {"subject": "roof tile close-up", "slots": [{"slot": "S04", "confidence": 0.9, "why": "tile"}], "observations": ["concrete pan tile"]},
]
TALK = {  # field -> answer, given only when that field is in the group being asked about
    "F03": {"value": ["3"], "basis": "corrected", "confidence": 0.9, "evidence": [{"segment": 2, "quote": "four to six months from now"}],
            "superseded": [{"segment": 1, "quote": "As soon as possible", "why": "changed later"}]},
    "F18": {"value": ["2"], "basis": "stated", "confidence": 0.7, "evidence": [{"segment": 3, "quote": "small heater under the sink"}]},
    "F31": {"value": None, "evidence": [{"segment": 5, "quote": "I'll send you the form"}], "note": "Date of birth is still open."},
    "F01": {"value": ["4"], "confidence": 0.9, "evidence": [{"segment": 40, "quote": "ten kilowatt peak please"}]},  # not in the source
    "F04": {"value": ["1"], "confidence": 0.8, "evidence": [{"segment": 2, "quote": "would you want it done"}]},     # wrong line cited
    "F13": {"value": ["9"], "confidence": 0.9, "evidence": [{"segment": 3, "quote": "small heater"}]},              # no such option
    "F29": {"value": ["< 5 m"], "basis": "measured", "confidence": 0.9, "evidence": [{"segment": 2, "quote": "four to six months"}]},  # the audit corrects it
}


def fake(system, user, images=None, model=None, max_tokens=0, meta=None, effort=None):
    if system.startswith("You look at one photo taken"):
        calls["photo"] += 1
        n = calls["photo"] - 1
        return {**PHOTOS[min(n, 3)], "answers": {0: ASK[0], 1: ASK[1], 2: [{"field": "F16", "value": ["No"], "confidence": 0.9}], 3: ASK[2]}.get(n, [])}
    if system.startswith("An installer's consultant visited a home"):
        asked = json.loads(user.split("Write the message as JSON.")[0])
        return {"message": f'Hello! Please send {len(asked["photos"])} photos and answer {len(asked["questions"])} questions.', "left_out": ["Meter cabinet replacement: only we can judge"]}
    if system.startswith("You compare what was SAID"):
        calls["contra"] = calls.get("contra", 0) + 1
        return {"contradictions": CONTRA}
    if system.startswith("Some site-visit checklists include a check of the photos"):
        calls["quality"] = calls.get("quality", 0) + 1
        return {"fields": [{"field": a, "options": [{"option": "No distracting reflections", "requires": "reflection"},
                                                    {"option": "Correct brightness (adjust the brightness settings)", "requires": "brightness"},
                                                    {"option": "No fingers, shadows or other objects in the picture", "requires": "obstruction"},
                                                    {"option": "Important areas photographed from different angles", "requires": "angles"}]}
                           for a in ("F46", "F55")] + [{"field": "F18", "options": [{"option": "Nope", "requires": "sharpness"}]}]}
    if system.startswith("You read one text source from a home visit"):
        calls["said"] = calls.get("said", 0) + 1
        if "voice note" in user.split(NL)[0]:
            return {"risks": []}
        return {"risks": [{"level": "high", "text": "Garage roof is Eternit.", "evidence": [{"segment": 3, "quote": "small heater under the sink"}]},
                          {"level": "high", "text": "Not in the source.", "evidence": [{"segment": 1, "quote": "the roof is made of gold"}]}]}
    if system.startswith("You get a conversation"):
        calls["roles"] += 1
        return {"speakers": {"Speaker 1": {"role": "consultant"}, "Speaker 2": {"role": "homeowner"}, "Speaker 3": {"role": "media"}}}
    if system.startswith("You fill fields of an installer's site-visit checklist from one text source"):
        calls["conversation"] += 1
        fields = user.split("Fields to fill from this source:")[1]
        if 'voice note' in user.split("\n")[0]:
            return {"answers": [{"field": "F13", "value": ["Frankfurt pan tile"], "confidence": 0.9, "evidence": [{"segment": 0, "quote": "Frankfurt pan tile"}]}]
                    if "F13 " in fields else []}
        return {"answers": [{"field": k, **v} for k, v in TALK.items() if f"{k} " in fields] + ["junk", {"field": "F99"}]}
    if system.startswith("You look at one photo from a home visit"):
        calls["photo_ask"] += 1
        return {"answers": ASK[calls["photo_ask"] - 1]}
    if system.startswith("You audit proposed answers"):
        calls["verify"] += 1
        blocks = [b for b in user.split(NL + NL) if b.startswith("C")]
        return {"checks": [{"id": b.split()[0], "verdict": "corrected", "value": ["5-10 m"], "why": "6.1 m is to the house, 4.2 m to the fence."}
                           if b.split()[1] == "F29" else
                           {"id": b.split()[0], "why": "A photo cannot show when the customer wants the project.",
                            "verdict": "unsupported" if b.split()[1] == "F03" and "evidence: a photo" in b else "supported"} for b in blocks]}
    if system.startswith("Sources of a home visit disagree"):
        calls["referee"] += 1
        return {"decisions": [{"field": "F18", "verdict": "resolved", "value": ["Hot water storage tank"], "why": "Photo shows a tank; homeowner mentions a heater."}]}
    if system.startswith("You review a filled site-visit checklist"):
        calls["flags"] += 1
        assert '"said": "Q1"' in user and "gold" not in user                                  # only risks whose quote is in the source
        return {"flags": [{"level": "low", "text": "Tank is small."}, {"level": "high", "text": "Old meter cabinet: replacement likely.",
                                                                    "photos": ["P01"], "fields": ["F16"]},
                          {"level": "high", "text": "Garage roof may contain asbestos.", "said": ["Q1", "Q9", "x"]}]}
    if system.startswith("The consultant is on site"):
        if "looking at this field while speaking: F17" in user and "sticker" in user.split("Fields:")[0]:
            return {"changes": [{"field": "F17", "value": "4711"}], "keep_as_note": False}
        if "looking at this field while speaking: F17" in user and "35225" in user.split("Fields:")[0]:
            return {"changes": [{"field": "F17", "value": "35225"}], "keep_as_note": False}
        if "looking at this field while speaking: F12" in user and "31 degrees" in user.split("Fields:")[0]:
            return {"changes": [{"field": "F12", "value": "31 degrees"}], "keep_as_note": False}
        if "What is that" in user.split("Fields:")[0]:
            return {"changes": [], "keep_as_note": False}
        if "beaver" in user.split("Fields:")[0]:
            return {"changes": [{"field": "F13", "value": ["Beaver tail"]}, {"field": "F02", "value": ["Perhaps"]}], "keep_as_note": False}
        return {"changes": [], "keep_as_note": True}   # a statement about the home that no field takes directly
    raise AssertionError("unexpected prompt: " + system[:60])


llm.json_call = fake


def jpeg(img):
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG")
    return buf.getvalue()


checklist = json.loads((ROOT / "checklists" / "reonic_example.en.json").read_text(encoding="utf-8"))
comp = cl.compile_checklist(checklist)
A = {a: f["id"] for a, f in comp["by_alias"].items()}
S = {a: s["id"] for a, (f, s) in comp["slots"].items()}
vid = visits.create("Test visit", checklist)["id"]
pids = [visits.add_photo(vid, jpeg(Image.effect_noise((640, 480), 90)), "a.jpg")["id"],
        visits.add_photo(vid, jpeg(Image.effect_noise((640, 480), 90).point(lambda v: v // 6)), "b.jpg")["id"],  # dark, not blurred
        visits.add_photo(vid, jpeg(Image.effect_noise((640, 480), 60)), "c.jpg")["id"]]
try:
    visits.add_photo(vid, b"not an image")
    raise AssertionError("a broken upload must be rejected")
except ValueError:
    pass
visits.add_source(vid, "transcript", "First appointment", [
    {"speaker": "Speaker 1", "text": "When would you want it done?", "timeSeconds": 1},
    {"speaker": "Speaker 2", "text": "As soon as possible.", "timeSeconds": 3},
    {"speaker": "Speaker 2", "text": "Well, realistically four to six months from now.", "timeSeconds": 9},
    {"speaker": "Speaker 2", "text": "We just have a small heater under the sink.", "timeSeconds": 14},
    {"speaker": "Speaker 1", "text": "And your date of birth?", "timeSeconds": 20},
    {"speaker": "Speaker 2", "text": "I'll send you the form.", "timeSeconds": 22},
    {"speaker": "Speaker 3", "text": "We loved our new heat pump from day one.", "timeSeconds": 30}])
pipeline.run(vid)
st = visits.load(vid)
assert st["stage"] == "done", st.get("error")
it = lambda alias: st["items"][A[alias]]  # noqa: E731

# --- photos: sorted into slots, unknown slots ignored, required slots left empty are reported -----------------
assert it("F15")["value"] == {S["S05"]: [pids[0]]} and it("F15")["status"] == "filled", it("F15")
assert it("F22")["value"] == {S["S07"]: [pids[1]]} and it("F22")["status"] == "missing", it("F22")
assert "Nameplate" in it("F22")["note"]
assert st["unsorted"] == [pids[2]], st["unsorted"]                      # the cat fits no slot
assert "too dark" in st["photos"][pids[1]]["analysis"]["issues"]        # measured by code and said by the model
# --- answers: evidence verified, corrections kept, nothing invented ------------------------------------------
assert it("F16")["display"] == "Yes" and it("F16")["evidence"][0]["photo"] == pids[0]
assert it("F03")["display"] == "In 4-6 months" and it("F03")["status"] == "filled"
assert [e["segment"] for e in it("F03")["evidence"] if e.get("superseded")] == [1]      # "as soon as possible" was replaced
assert it("F04")["evidence"][0]["segment"] == 0                                         # quote re-anchored to its real line
assert it("F01")["status"] == "needs_human" and not it("F01")["evidence"]               # quote not in the transcript
assert it("F31")["status"] == "missing" and it("F31")["evidence"][0]["quote"].startswith("I'll send")  # asked, not answered
assert it("F13")["status"] == "missing" and it("F13")["value"] is None                  # those options do not exist
assert st["candidates"]["photo"][pids[0]][A["F03"]]["value"] is None                    # the audit dropped the photo's guess
assert st["candidates"]["photo"][pids[2]] == {}                                         # answers of an unusable photo are ignored
assert it("F02")["status"] == "missing"                                                 # never mentioned
assert it("F29")["display"] == "5-10 m" and it("F29")["status"] == "filled" and "Corrected on a second look" in it("F29")["note"]
# --- photo vs conversation: always a conflict for the human, whatever the referee says -----------------------
assert it("F18")["status"] == "conflict" and len(it("F18")["alternatives"]) == 2, it("F18")
assert {e["type"] for e in it("F18")["evidence"]} == {"photo", "transcript"}
# --- flags, gaps, signatures --------------------------------------------------------------------------------
kinds = [(x["level"], x["kind"]) for x in st["flags"]]
assert kinds == [("high", "risk"), ("high", "risk"), ("medium", "conflict"), ("low", "quality")], kinds   # the flag without evidence is gone
assert st["flags"][1]["quotes"][0]["quote"] == "small heater under the sink" and st["flags"][1]["quotes"][0]["segment"] == 3   # said only
assert A["F31"] in [g["field"] for g in st["gaps"]] and A["F22"] in [g["field"] for g in st["gaps"]]
assert not any(f["type"] == "Signature" and f["id"] in st["items"] for f in comp["fields"])
assert st["sources"][0]["roles"]["Speaker 3"]["role"] == "media"
assert it("F46")["status"] == "missing" and "No photos in this part" in it("F46")["note"]   # nothing there to check yet
assert st["ran"] is True
print("pipeline OK:", st["counts"])

# --- the user refines: a correction sticks, a placed photo stays, only new material goes to the model ---------
pipeline.set_item(vid, A["F18"], [comp["by_alias"]["F18"]["options"][0]["id"], "Instantaneous water heater"])
pipeline.pin_photo(vid, pids[2], [S["S08"], "nonsense"])
pipeline.pin_photo(vid, pids[1], [S["S07"], S["S13"]])                                    # the dark photo also documents the meter
visits.add_source(vid, "voice_note", "On the roof", [{"speaker": "Consultant", "text": "The tile is a Frankfurt pan tile."}])
visits.add_photo(vid, jpeg(Image.effect_noise((640, 480), 30)), "d.jpg")
before = dict(calls)
pipeline.run(vid, "refine")
st = visits.load(vid)
assert st["stage"] == "done", st.get("error")
assert it("F18")["source"] == "human" and it("F18")["status"] == "filled" and len(it("F18")["value"]) == 2
assert it("F18")["before"]["status"] == "conflict" and "conflict" not in st["counts"]
assert it("F22")["value"][S["S08"]] == [pids[2]] and it("F22")["evidence"][-1]["note"] == "Placed by the user"
assert it("F13")["display"] == "Frankfurt pan tile" and {e["type"] for e in it("F13")["evidence"]} == {"photo", "voice_note"}
assert it("F14")["status"] == "filled"                                                  # the new tile photo found its slot
q = it("F46")                                                                            # the checklist's own photo quality check
assert q["status"] == "needs_human" and q["display"] == "No distracting reflections, No fingers, shadows or other objects in the picture", q
assert "P02 (too dark)" in q["note"] and "only one photo per subject" in q["note"] and q["evidence"][0]["photo"] == pids[1]
assert it("F55")["status"] == "missing" and it("F18")["source"] == "human" and calls["quality"] == 1   # mapped once per checklist
assert calls["photo"] - before["photo"] == 1 and calls["roles"] == before["roles"]      # only the new photo was read
assert calls["conversation"] - before["conversation"] == 1                              # only the voice note was read, in one call
try:
    pipeline.set_item(vid, A["F13"], "Thatch")
    raise AssertionError("an option that does not exist must be refused")
except ValueError:
    pass
got = pipeline.hear(vid, "Correction, the tiles are beaver tail.")                     # voice correction: one call, no re-run
st = visits.load(vid)
assert got["reply"] == "Updated Tile type: Beaver tail." and not got["kept_as_note"], got
assert it("F13")["source"] == "human" and "beaver tail" in it("F13")["evidence"][0]["note"]
assert pipeline.hear(vid, "The garden gate is locked on Sundays.")["kept_as_note"]       # anything else is kept as a note
assert visits.load(vid)["sources"][-1]["kind"] == "voice_note" and not visits.load(vid)["sources"][-1]["read"]
assert [x["read"] for x in visits.load(vid)["sources"]][-2:] == [True, False]            # the correction is on record, not re-read
CONTRA += [{"field": "F04", "photo": "P01", "shows": "an offer letter on the cabinet door", "value": ["No"]},
           {"field": "F18", "photo": "P01", "shows": "a tank", "value": ["Hot water storage tank"]},     # set by a person: left alone
           {"field": "F04", "photo": "P02", "shows": "again"}, {"field": "F77", "photo": "P01"}, {"field": "F03", "photo": "P99"}]
with visits.edit(vid) as s:
    s.pop("contra", None)
pipeline.run(vid, "again")
st = visits.load(vid)
assert it("F04")["status"] == "conflict" and "Photo P01 shows an offer letter" in it("F04")["note"], it("F04")
assert [(a["display"], a["from"]) for a in it("F04")["alternatives"]] == [("Yes", "the conversation"), ("No", "photo P01")]
assert it("F04")["evidence"][-1] == {"type": "photo", "photo": pids[0], "note": "an offer letter on the cabinet door"}
assert it("F18")["source"] == "human" and it("F03")["status"] == "filled"
n = calls["contra"]
pipeline.run(vid, "again")                                                              # same inputs: not asked again
assert calls["contra"] == n and visits.load(vid)["items"][A["F04"]]["status"] == "conflict"
flat = {"metrics": photos.prepare(jpeg(Image.new("RGB", (640, 480), (150, 150, 150))))["metrics"]}
assert flat["metrics"]["measured_issues"] == ["blurry"]
assert pipeline._clean_photo({"usable": True}, comp, flat)["usable"] is False            # measured blur wins over the model
# --- voice goes to the field the user is looking at -----------------------------------------------------------
voice_calls = lambda: sum(1 for s in visits.load(vid)["sources"] if s["kind"] == "voice_note")  # noqa: E731
was17, n_src = visits.load(vid)["items"][A["F17"]]["display"], len(visits.load(vid)["sources"])
got = pipeline.hear(vid, "35225.", focus=A["F17"])                                     # a bare number, said at a text field
assert got["changed"][0]["display"] == "35225" and not got["kept_as_note"], got
assert pipeline.undo_last(vid)["said"] == "35225." and pipeline.undo_last(vid) is None  # taken back, once
assert visits.load(vid)["items"][A["F17"]]["display"] == was17 and len(visits.load(vid)["sources"]) == n_src
got = pipeline.hear(vid, "What is that?", focus=A["F17"])                              # not an answer: nothing is written or kept
assert not got["changed"] and not got["kept_as_note"] and visits.load(vid)["items"][A["F17"]]["display"] == was17, got
assert len(visits.load(vid)["sources"]) == n_src and pipeline.undo_last(vid) is None
got = pipeline.hear(vid, "35225.", focus=A["F17"])
got = pipeline.hear(vid, "Not sure", focus=A["F16"])                                   # an option, said as written: no model call
assert got["changed"] == [{"field": A["F16"], "title": "Meter cabinet replacement", "display": "Not sure"}], got
got = pipeline.hear(vid, "The cabinet has the number 4711 on a sticker.", focus=A["F17"])
assert got["changed"][0]["display"] == "4711", got
got = pipeline.hear(vid, "35225")                                                      # no field in view: never guessed into one
assert not got["changed"] and got["kept_as_note"], got
assert visits.load(vid)["items"][A["F17"]]["display"] == "4711" and visits.load(vid)["items"][A["F16"]]["source"] == "human"
pipeline.set_item(vid, A["F20"], None, na=True)                                        # not applicable: allowed instead of an answer
pipeline.sort_photos(vid)
assert visits.load(vid)["items"][A["F20"]]["display"] == "Not applicable"
assert visits.load(vid)["story"]["new"] >= 4 and visits.load(vid)["story"]["steps"]     # the big run is kept for the page
pipeline.pin_photo(vid, pids[1], [S["S07"]])                                           # moved away again: the quality item follows
assert visits.load(vid)["items"][A["F46"]]["status"] == "missing" and calls["quality"] == 1
print("refine OK:", st["counts"])

# --- any checklist: show / hide conditions from checklist.types.ts ------------------------------------------
cond = lambda action, filled: {"action": action, "condition": {"type": "partFilled", "filled": filled, "itemId": "q", "partId": "yes"}}  # noqa: E731
other = cl.compile_checklist({"type": "h360Request", "blocks": [
    {"name": "A", "segments": [{"name": "s", "items": [
        {"id": "q", "type": "Radio", "title": "Heat pump wanted?", "required": True, "parts": [{"id": "yes", "text": "Yes"}, {"id": "no", "text": "No"}]},
        {"id": "shown", "type": "Freetext", "title": "Which one?", "conditionalAction": cond("show", True)},
        {"id": "gone", "type": "Freetext", "title": "Why not?", "conditionalAction": cond("hide", True)}]}]},
    {"name": "B", "conditionalAction": cond("show", True), "segments": [{"name": "t", "items": [
        {"id": "pic", "type": "Image", "title": "Boiler", "parts": [{"id": "p", "title": "Boiler", "required": True, "maxAttachments": 1}]},
        {"id": "sig", "type": "Signature", "title": "Sign"}, {"id": "plan", "type": "PlannedLayout", "title": "Layout"}]}]}]})
assert cl.hidden_fields(other, {}) == {"shown", "pic", "sig", "plan"}
assert cl.hidden_fields(other, {"q": {"value": "yes"}}) == {"gone"}
assert cl.hidden_fields(other, {"q": {"value": "no"}}) == {"shown", "pic", "sig", "plan"}
assert [f["alias"] for f in other["fields"] if f["fillable"]] == ["F01", "F02", "F03", "F04"] and not other["by_id"]["plan"]["fillable"]
assert cl.clean_value(other["by_id"]["pic"], {"p": ["a", "b"], "x": ["c"]}) == {"p": ["a"]}  # slot limit, unknown slot
f29, f33 = comp["by_alias"]["F29"], comp["by_alias"]["F33"]                                  # option texts with brackets and symbols
assert cl.display(f29, cl.clean_value(f29, ["Detached (> 50 m)"])) == "Detached (> 50 m)"
assert cl.display(f33, cl.clean_value(f33, "EEBUS (digital)")) == "EEBUS (digital)" and cl.clean_value(f33, "eebus digital") is not None
assert cl.display(f29, cl.clean_value(f29, "5)")) == "< 5 m" and cl.clean_value(f29, "7") is None and cl.clean_value(f33, "EEBUS") is None
print("any-checklist OK")

# --- the API the page uses ----------------------------------------------------------------------------------
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

with TestClient(app) as c:
    new = c.post("/api/visits", json={"name": "Via API"}).json()["id"]
    assert c.post(f"/api/visits/{new}/photos?name=x.jpg", content=jpeg(Image.effect_noise((320, 240), 50))).status_code == 200
    assert c.post(f"/api/visits/{new}/photos", content=b"nope").status_code == 400
    assert c.post(f"/api/visits/{new}/sources", json={"kind": "voice_note", "text": "Roof pitch is 28 degrees."}).json()["segments"] == 1
    got = c.get(f"/api/visits/{vid}").json()
    assert len(got["fields"]) == 76 and "candidates" not in got and "checklist" not in got
    assert c.get(f"/api/visits/{vid}?since={got['version']}").json() == {"unchanged": True, "version": got["version"]}
    assert c.get(f"/api/visits/{vid}/photos/{pids[0]}?size=thumb").headers["content-type"] == "image/jpeg"
    assert c.put(f"/api/visits/{vid}/items/{A['F02']}", json={"value": "Yes"}).status_code == 200
    assert c.put(f"/api/visits/{vid}/items/{A['F02']}", json={"value": "Maybe"}).status_code == 400
    assert c.get(f"/api/visits/{vid}").json()["items"][A["F02"]]["display"] == "Yes"
    assert c.put(f"/api/visits/{vid}/items/{A['F09']}", json={"na": True}).status_code == 200
    assert c.patch(f"/api/visits/{new}", json={"name": "Renamed"}).status_code == 200
    assert [v for v in c.get("/api/visits").json() if v["name"] == "Renamed"][0]["photos"] == 1
    assert c.post(f"/api/visits/{new}/say?mode=note", json={"text": "Gate code is 42."}).json()["reply"] == "Note added."
    assert c.post(f"/api/visits/{new}/undo").json()["said"] == "Gate code is 42."        # the note is gone again
    assert c.post(f"/api/visits/{new}/undo").status_code == 409
    assert not [s for s in c.get(f"/api/visits/{new}").json()["sources"] if "Gate code" in s["segments"][0]["text"]]
    said = c.post(f"/api/visits/{vid}/say?field={A['F12']}", json={"text": "31 degrees"}).json()   # typed or spoken at a field
    assert said["changed"][0]["title"] == "Roof pitch" and said["changed"][0]["display"] == "31 degrees", said
    assert isinstance(c.get("/api/eval").json(), list)
    out = c.get(f"/api/visits/{vid}/export")                                                # the filled checklist as a file
    assert "attachment" in out.headers["content-disposition"] and out.headers["content-disposition"].endswith('.checklist.json"')
    out = out.json()
    tile, cab = out["items"][A["F13"]], out["items"][A["F15"]]
    assert tile["value"] == "Beaver tail" and tile["answered_by"] == "human" and "Pantile" in tile["options"], tile
    assert cab["value"] == {"Open meter cabinet": ["a.jpg"]} and cab["evidence"][0]["file"] == "a.jpg", cab   # photos by file name
    said = next(e for it in out["items"].values() for e in it["evidence"] if e["type"] == "transcript")
    assert said["quote"] and said["segment"] is not None and said["speaker"] and "source" in said
    assert set(it["status"] for it in out["items"].values()) <= {"filled", "missing", "conflict", "needs_human"}
    assert out["flags"] and out["flags"][0]["level"] in ("high", "medium", "low") and len(out["left_for_a_person_to_sign"]) == 7
    assert not any(it["type"] == "Signature" for it in out["items"].values()) and len(out["photos"]) == len(visits.load(vid)["photo_order"])
    # --- remove what should not be there ------------------------------------------------------------------
    gone = visits.load(vid)
    tile_pid = next(p for p in gone["photo_order"] if gone["photos"][p]["name"] == "c.jpg")
    assert c.delete(f"/api/visits/{vid}/photos/{tile_pid}").json() == {"ok": True, "checklist": "updating"}
    for _ in range(80):
        got = c.get(f"/api/visits/{vid}").json()
        if got["stage"] == "done" and tile_pid not in got["photo_order"]:
            break
        time.sleep(0.1)
    assert tile_pid not in got["photos"] and not visits.photo_path(vid, tile_pid) and got["stage"] == "done", got["stage"]
    left = [(k, it["status"], it.get("source"), [e for e in it["evidence"] if e.get("photo") == tile_pid]) for k, it in got["items"].items()
            if any(e.get("photo") == tile_pid for e in it["evidence"])]
    assert not left, left
    assert not any(tile_pid in ids for it in got["items"].values() if isinstance(it["value"], dict) for ids in it["value"].values())
    assert visits.add_photo(vid, jpeg(Image.new("RGB", (64, 48), (90, 20, 20))), "z.jpg")["alias"] not in [
        p["alias"] for k, p in got["photos"].items()]                                     # a new photo never takes an old name
    note = next(s for s in got["sources"] if s["kind"] == "voice_note")
    assert c.delete(f"/api/visits/{vid}/sources/{note['id']}").status_code == 200
    assert c.delete(f"/api/visits/{vid}/photos/{tile_pid}").status_code == 409               # not while the copilot is reading
    for _ in range(80):
        if c.get(f"/api/visits/{vid}").json()["stage"] == "done":
            break
        time.sleep(0.1)
    assert c.delete(f"/api/visits/{vid}/sources/{note['id']}").status_code == 404
    assert note["id"] not in [s["id"] for s in visits.load(vid)["sources"]] and note["id"] not in visits.load(vid)["candidates"]["text"]
    lone = c.post("/api/visits", json={"name": "Only a note"}).json()["id"]
    sid = c.post(f"/api/visits/{lone}/sources", json={"kind": "voice_note", "text": "Gate code 42."}).json()["id"]
    assert c.delete(f"/api/visits/{lone}/sources/{sid}").json()["checklist"] == "empty"     # nothing left: an empty visit again
    ask = c.get(f"/api/visits/{vid}/ask").json()                                            # the draft for the homeowner
    assert ask["message"].startswith("Hello! Please send") and ask["left_out"] and ask["photos"] and ask["questions"], ask
    assert "Nameplate of the current heating system" in [p["photo"] for p in ask["photos"]]   # its photo was deleted: asked for again
    assert all(q["question"] != "Tile type" for q in ask["questions"])                      # answered: not asked again
    assert c.post(f"/api/visits/{new}/check").status_code == 200                           # capture: read and sort the photos only
    for _ in range(50):
        got = c.get(f"/api/visits/{new}").json()
        if got["stage"] == "idle" and got["photos"][got["photo_order"][0]]["analysis"]:
            break
        time.sleep(0.1)
    assert got["stage"] == "idle" and not got["ran"] and got["photos"][got["photo_order"][0]]["analysis"]["subject"], got["stage"]
    assert all(comp["by_id"][k]["type"] == "Image" for k in got["items"]) and not got.get("counts")  # no answers yet
    assert c.post(f"/api/visits/{new}/followups", json={"text": "Please send a photo", "channel": "email"}).status_code == 200
    assert c.get(f"/api/visits/{new}").json()["followups"][0]["channel"] == "email"
    lists = c.get("/api/checklists").json()
    assert any(x["photo_slots"] == 18 and x["questions"] == 39 for x in lists), lists
    assert len(c.get(f"/api/visits/{vid}/trace").json()) >= 6 and c.get("/api/visits/nope").status_code == 404
print("visit API OK")
