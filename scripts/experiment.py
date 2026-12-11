"""Langfuse experiments: every pipeline version on the same dataset, scored by Python against the answer keys.

    python scripts/experiment.py setup                 # dataset 'reonic-transcripts' (3 visits + answer keys)
    python scripts/experiment.py run v1 v2 v3 v4       # one experiment run per version

Model answers are cached by input, so re-running an old version costs nothing and reproduces it exactly.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from langfuse import Evaluation  # noqa: E402

from app import config, lab, llm, store  # noqa: E402
from app.checklist import default_checklist  # noqa: E402
from app.pipeline import baseline, reconcile, transcript  # noqa: E402

DATASET = "reonic-transcripts"
CL = default_checklist()


def _segments(n):
    return json.loads((config.DATA_DIR / "transcripts" / f"transcript-{n}.json").read_text(encoding="utf-8"))["segments"]


def _key(n):
    return json.loads((config.DATA_DIR / "lab" / "answer_keys" / f"transcript-{n}.json").read_text(encoding="utf-8"))["items"]


def v1(segs):
    return baseline.run(CL, segs)


def v2(segs):
    ext = transcript.extract(CL, segs, roles_model=config.MODEL)
    kept, _ = reconcile.ground(ext["claims"], segs, CL, ext["roles"].get("out_of_scope"))
    return reconcile.reconcile(CL, kept)


def v3(segs):
    ext = transcript.extract_v3(CL, segs, chunk=999, roles_model=config.MODEL)
    return reconcile.verify_answers(CL, ext["answers"], segs)[0]


def v4(segs):
    ext = transcript.extract_v3(CL, segs, chunk=4)
    return reconcile.verify_answers(CL, ext["answers"], segs)[0]


VERSIONS = {
    "v1": ("v1-giant-prompt", v1, "Whole checklist + whole transcript in one prompt (baseline)."),
    "v2": ("v2-typed-claims", v2, "Typed claims per block, Python ranks them. Lost: 87%, invented 10."),
    "v3": ("v3-section-answers", v3, "Answer + typed history per block, Python verifies every quote."),
    "v4": ("v4-split-fast", v4, "v3 split into ~4-item calls + fast model for speaker roles: same accuracy, ~2x faster."),
    "v5": ("v5-complete-notes", v4, "v4 + prompt: keep every stated fact in open notes fields (judge found facts dropped)."),
}


def setup():
    items = []
    for n in ("1", "2", "3"):
        key = _key(n)
        items.append({"id": f"reonic-transcript-{n}", "input": {"transcript": n, "segments": len(_segments(n))},
                      "expected_output": {k: {"status": v["status"], "value": v["value_text"]} for k, v in key.items()},
                      "metadata": {"source": "Reonic example transcript", "traps": sum(1 for v in key.values() if v.get("note"))}})
    llm.lf_dataset(DATASET, items, "Reonic's 3 site-visit transcripts with our answer keys (55 fields each).")
    print("dataset ready:", DATASET, len(items), "items")


def run(version):
    name, fn, desc = VERSIONS[version]

    def task(*, item, **kw):
        n = item.input["transcript"]
        t0 = time.time()
        state = fn(_segments(n))
        sc = lab.score(CL, state, _key(n))
        ft = lab.judge_freetext(CL, state, _key(n))
        return {"score": {k: sc[k] for k in ("accuracy", "choice_accuracy", "invented", "counts")},
                "freetext": {k: ft[k] for k in ("n", "correct", "partial", "wrong", "score")},
                "freetext_misses": [f"{r['grade']}: {r['question']}: {r['reason']}" for r in ft["rows"] if r["grade"] != "correct"],
                "seconds": round(time.time() - t0, 1),
                "misses": [f"{r['outcome']}: {r['title']} (expected {r['expected']['value']}, got {r['got']['value']})"
                           for r in sc["rows"] if r["outcome"] != "correct"]}

    def accuracy(*, output, **kw):
        return Evaluation(name="accuracy", value=output["score"]["accuracy"], comment="; ".join(output["misses"])[:500])

    def invented(*, output, **kw):
        return Evaluation(name="invented", value=output["score"]["invented"],
                          comment="answers filled where the visit does not settle them (Reonic: flag, don't invent)")

    def freetext(*, output, **kw):
        return Evaluation(name="freetext_content", value=output["freetext"]["score"] or 0,
                          comment="LLM-as-judge vs answer key (correct=1, partial=0.5): " + "; ".join(output["freetext_misses"])[:450])

    def avg(*, item_results, **kw):
        acc = [r.evaluations[0].value for r in item_results if r.evaluations]
        return Evaluation(name="avg_accuracy", value=round(sum(acc) / len(acc), 3) if acc else 0)

    res = llm.lf_experiment(DATASET, name, task, [accuracy, invented, freetext], [avg], description=desc,
                            metadata={"model": config.MODEL, "fast_model": config.MODEL_FAST})
    print(res.format() if hasattr(res, "format") else res)


if __name__ == "__main__":
    store.init()
    if sys.argv[1] == "setup":
        setup()
    else:
        for v in sys.argv[2:]:
            run(v)
