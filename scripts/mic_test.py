"""The voice path end to end, with a real browser and a fake microphone.

  python scripts/mic_test.py <visit id> ["what to say"] [--field "Meter cabinet number"] [--tap]

--field opens that answer first, so what is said should land in it. --discard presses Discard instead of Send,
--undo presses Undo after sending; both must leave the checklist as it was. --tap taps the orb to start and taps again to
stop, instead of holding it.

Speaks the sentence with text-to-speech into a WAV file, starts headless Edge/Chrome with that file as its microphone,
opens the visit, holds the orb for as long as the sentence lasts, lets go, and prints what the app heard and changed.
This covers what a unit test cannot: getUserMedia, MediaRecorder, the upload, speech-to-text and the update of the page.
Needs the app on http://localhost:8000 and OPENAI_API_KEY. On Windows run it from PowerShell.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from scripts.shot import BROWSERS  # noqa: E402

PORT, APP = 9333, "http://localhost:8000"
HOLD_AND_READ = """
(async () => {
  const wait = ms => new Promise(r => setTimeout(r, ms)), orb = document.querySelector("#orb");
  for (let i = 0; i < 40 && (!orb || document.querySelector("#dock").hidden); i++) await wait(250);
  const cfg = %s, press = up => orb.dispatchEvent(new PointerEvent(up ? "pointerup" : "pointerdown", {bubbles: true}));
  if (cfg.field) { const f = V.fields.find(x => x.title === cfg.field); if (!f) return JSON.stringify({error: "no such field"}); go(whereIs(f.id)); await wait(1200); }
  const before = JSON.stringify(Object.fromEntries(Object.entries(V.items).map(([k, v]) => [k, v.display])));
  press(false);
  if (cfg.tap) { await wait(80); press(true); }
  await wait(cfg.ms);
  const recording = orb.classList.contains("rec"), listening = document.querySelector("#caption").innerText.split("\\n")[0];
  if (cfg.tap) { press(false); await wait(80); }
  press(true);
  const bar = document.querySelector("#heard"), unchanged = () => JSON.stringify(Object.fromEntries(Object.entries(V.items).map(([k, v]) => [k, v.display]))) === before;
  for (let i = 0; i < 80 && bar.hidden; i++) await wait(250);          // it is written down first, nothing is sent yet
  const shown = !bar.hidden, heardText = document.querySelector("#heardText").value, ask = document.querySelector("#heardFor").innerText;
  await wait(1500);
  const waited = unchanged();                                           // still nothing written while it waits for Send
  let cap = "", undone = null;
  if (cfg.discard) { document.querySelector('[data-act="heard-no"]').click(); await wait(1500); cap = document.querySelector("#caption").innerText; }
  else { bar.requestSubmit();
    for (let i = 0; i < 80; i++) { await wait(250); cap = document.querySelector("#caption").innerText;
      if (cap && !/^Sending/.test(cap) && !document.querySelector("#orb").classList.contains("think")) break; }
    await wait(800); }
  const was = JSON.parse(before), changed = V.fields.filter(f => V.items[f.id] && V.items[f.id].display !== was[f.id])
    .map(f => f.title + ": " + V.items[f.id].display + " [" + (V.items[f.id].source || "") + "]");
  if (cfg.undo) { const b = document.querySelector('#caption [data-act="undo"]'); if (b) { b.click(); await wait(2500); undone = unchanged(); } else undone = "no undo button"; }
  return JSON.stringify({recording, listening, shown, heardText, ask, waited, undone, caption: cap, changed, notes: V.sources.filter(s => s.kind === "voice_note").length,
                         error: (document.querySelector(".fatal") || {}).textContent || null});
})()
"""


def main():
    args = sys.argv[1:]
    tap, discard, undo = "--tap" in args, "--discard" in args, "--undo" in args
    field = args[args.index("--field") + 1] if "--field" in args else ""
    args = [a for a in args if a not in ("--tap", "--discard", "--undo", "--field", field)]
    vid = args[0]
    text = args[1] if len(args) > 1 else "Correction, the tiles are Frankfurt pan tiles, and the roof pitch is thirty degrees."
    from app import config
    import openai
    from websockets.sync.client import connect

    tmp = Path(tempfile.gettempdir()) / "mic-test"
    tmp.mkdir(exist_ok=True)
    wav = tmp / "say.wav"
    wav.write_bytes(openai.OpenAI(api_key=config.OPENAI_API_KEY).audio.speech.create(
        model=config.TTS_MODEL, voice=config.TTS_VOICE, input=text, response_format="wav").content)
    with wave.open(str(wav)) as w:
        frames = w.getnframes()
        seconds = (frames if 0 < frames < 10 ** 8 else (wav.stat().st_size - 44) // (w.getsampwidth() * w.getnchannels())) / w.getframerate()
    print(f'saying ({seconds:.1f} s): "{text}"')

    exe = next((b for b in BROWSERS if os.path.exists(b)), None) or sys.exit("Edge or Chrome not found")
    browser = subprocess.Popen([exe, "--headless=new", f"--remote-debugging-port={PORT}", "--remote-allow-origins=*", "--no-first-run",
                                f"--user-data-dir={tmp / 'profile'}", "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream",
                                f"--use-file-for-fake-audio-capture={wav}%noloop", "--window-size=1280,720",
                                f"{APP}/app#/v/{vid}/review"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        page = None
        for _ in range(60):
            try:
                pages = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json", timeout=2))
                page = next((p for p in pages if p.get("type") == "page" and APP in p.get("url", "")), None)
                if page:
                    break
            except OSError:
                pass
            time.sleep(0.5)
        if not page:
            sys.exit("the browser did not open the page")
        with connect(page["webSocketDebuggerUrl"], max_size=None) as ws:
            ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate", "params": {
                "expression": HOLD_AND_READ % json.dumps({"ms": int(seconds * 1000 + 900), "field": field, "tap": tap, "discard": discard, "undo": undo}), "awaitPromise": True, "returnByValue": True}}))
            while True:
                msg = json.loads(ws.recv(timeout=90))
                if msg.get("id") == 1:
                    break
        res = msg["result"]
        if res.get("exceptionDetails"):
            sys.exit("page error: " + json.dumps(res["exceptionDetails"])[:600])
        out = json.loads(res["result"]["value"])
        if out.get("error") and "recording" not in out:
            sys.exit(out["error"])
        print("microphone recorded:", out["recording"], "|", out["listening"])
        print("shown before sending:", out["shown"], "|", out["ask"], "|", repr(out["heardText"]), "| nothing written while waiting:", out["waited"])
        print("the app answered:  ", out["caption"].replace("\n", " | "))
        if undo:
            print("undo put it back:  ", out["undone"])
        print("fields changed:    ", out["changed"] or "none")
        print("voice notes kept:  ", out["notes"], "| page error:", out["error"])
        ok = out["recording"] and not out["error"] and out["shown"] and out["waited"] and (
            not out["changed"] if discard else out["undone"] is True if undo else (out["changed"] or out["notes"]))
        print("\nMIC TEST", "PASSED" if ok else "FAILED")
        sys.exit(0 if ok else 1)
    finally:
        browser.terminate()


if __name__ == "__main__":
    main()
