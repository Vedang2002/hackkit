"""Run a pipeline variant on Reonic's transcripts and score it against the answer keys.

    python scripts/lab.py --variant pipeline --name v2-pipeline
    python scripts/lab.py --variant giant --name v1-giant-prompt
    python scripts/lab.py --variant pipeline --transcripts 1 --name try

Writes data/lab/results/<name>.json and prints a table. With Langfuse keys set, each transcript is one trace
(session = the run name) with scores: accuracy, choice_accuracy, invented.
"""
import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app import config, lab, llm, store  # noqa: E402
from app.checklist import default_checklist  # noqa: E402
from app.pipeline import baseline, reconcile, transcript  # noqa: E402

RESULTS = config.DATA_DIR / "lab" / "results"


def run_pipeline(cl, segments):
    ext = transcript.extract(cl, segments)
    with llm.span("S5 grounding gate") as s:
        kept, dropped = reconcile.ground(ext["claims"], segments, cl, ext["roles"].get("out_of_scope"))
        s.update(output={"kept": len(kept), "dropped": [{"item": d["item_id"], "why": d["dropped"]} for d in dropped]})
    with llm.span("S6 reconcile") as s:
        state = reconcile.reconcile(cl, kept)
        s.update(output={k: v["status"] for k, v in state.items()})
    return state, {"roles": ext["roles"], "claims": len(ext["claims"]), "dropped": dropped}


def run_v3(cl, segments):
    ext = transcript.extract_v3(cl, segments)
    with llm.span("S5 verify answers (Python)") as s:
        state, dropped = reconcile.verify_answers(cl, ext["answers"], segments)
        s.update(output={"dropped": dropped, "status": {k[:8]: v["status"] for k, v in state.items()}})
    return state, {"roles": ext["roles"], "dropped": dropped}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", choices=["pipeline", "giant", "v3"], default="pipeline")
    ap.add_argument("--name", default=None)
    ap.add_argument("--transcripts", default="1,2,3")
    a = ap.parse_args()
    name = a.name or f"{a.variant}-{int(time.time())}"
    store.init()
    cl = default_checklist()
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = {"name": name, "variant": a.variant, "model": config.MODEL, "transcripts": {}}
    for n in a.transcripts.split(","):
        tpath = config.DATA_DIR / "transcripts" / f"transcript-{n}.json"
        key = json.loads((config.DATA_DIR / "lab" / "answer_keys" / f"transcript-{n}.json").read_text(encoding="utf-8"))["items"]
        segments = json.loads(tpath.read_text(encoding="utf-8"))["segments"]
        t0 = time.time()
        with llm.span(f"lab {name} · transcript-{n}", as_type="chain", input={"transcript": n, "variant": a.variant},
                      session_id=f"lab-{name}", tags=["lab", a.variant]) as root:
            if a.variant == "giant":
                state, extra = baseline.run(cl, segments), {}
            elif a.variant == "v3":
                state, extra = run_v3(cl, segments)
            else:
                state, extra = run_pipeline(cl, segments)
            sc = lab.score(cl, state, key)
            root.update(output={k: sc[k] for k in ("accuracy", "choice_accuracy", "invented", "counts")})
            llm.score_trace("accuracy", sc["accuracy"])
            llm.score_trace("choice_accuracy", sc["choice_accuracy"])
            llm.score_trace("invented", sc["invented"], comment="filled where the visit does not settle it")
            url = llm.current_trace_url()
        sc["seconds"] = round(time.time() - t0, 1)
        sc["trace"] = url
        out["transcripts"][n] = {**sc, "state": state, **({"dropped": extra.get("dropped", []), "roles": extra.get("roles")} if extra else {})}
        print(f"transcript-{n}: accuracy {sc['accuracy']:.0%} · choice {sc['choice_accuracy']:.0%} · "
              f"invented {sc['invented']} · {sc['counts']} · {sc['seconds']}s")
        for r in sc["rows"]:
            if r["outcome"] != "correct":
                print(f"   {r['outcome']:13s} {r['title'][:45]:45s} expected {str(r['expected']['value'])[:40]:40s} got {str(r['got']['value'])[:40]} ({r['got']['status']})")
    llm.flush()
    tot = [v for v in out["transcripts"].values()]
    out["summary"] = {"accuracy": round(sum(v["accuracy"] for v in tot) / len(tot), 3),
                      "choice_accuracy": round(sum(v["choice_accuracy"] for v in tot) / len(tot), 3),
                      "invented": sum(v["invented"] for v in tot)}
    (RESULTS / f"{name}.json").write_text(json.dumps(out, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
    print("SUMMARY", out["summary"], "->", RESULTS / f"{name}.json")


if __name__ == "__main__":
    main()
