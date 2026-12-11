"""Replay the 'Before you leave' moment on a stored visit: add photos one by one and show the gate after each.

    python scripts/gate_replay.py <visit_id> data/demo/fuse-closed.png data/demo/fuse-open.png
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def show(label, r, secs):
    g = r["gate"]
    print(f"{label}: {secs:.1f}s  safe_to_leave={g['safe_to_leave']}  blocking={g['blocking']}\n  SAY: {g['say']}")
    for t in g["todo"][:6]:
        print(f"   {t['rank']:2d}. [{t['kind']}] {t['ask'][:100]}")


vid, photos = sys.argv[1], [Path(p) for p in sys.argv[2:]]
with TestClient(app) as c:
    for p in photos:                                   # start clean: remove earlier copies of the replay photos
        (Path("data/visits") / vid / "photos" / p.name).unlink(missing_ok=True)
    t = time.time()
    show("before", c.post(f"/api/visits/{vid}/run").json(), time.time() - t)
    for p in photos:
        c.post(f"/api/visits/{vid}/photos", files=[("files", (p.name, p.read_bytes(), "image/png"))])
        t = time.time()
        show(f"+ {p.name}", c.post(f"/api/visits/{vid}/run").json(), time.time() - t)
