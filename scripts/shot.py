"""Screenshot pages with headless Edge or Chrome, for the UI review loop (docs/UI_BRIEF.md).

  python scripts/shot.py name=url [name=url ...] [--size 1280x720] [--wait 4000] [--phone]     -> var/shots/<name>.png

--phone renders the page in a 390x844 frame (headless windows cannot be narrower than about 500 px).
On this Windows machine run it from PowerShell; Edge does not start from the Git Bash sandbox.

Every screen of the app is addressable by URL, so each state can be captured without clicking.
"""
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe", "/usr/bin/google-chrome", "/usr/bin/chromium",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"]


PHONE = (390, 844)


def shoot(name, url, size, wait, phone=False):
    exe = next((b for b in BROWSERS if os.path.exists(b)), None) or sys.exit("Edge or Chrome not found")
    tmp = Path(tempfile.gettempdir()) / "shots"
    tmp.mkdir(exist_ok=True)
    png = tmp / f"{name}.png"
    png.unlink(missing_ok=True)
    w, h = size.split("x")
    if phone:  # the app's own phone frame page: /static/phone.html?shot&<route>
        from urllib.parse import quote
        base, _, route = url.partition("#")
        w, h, url = PHONE[0] + 130, PHONE[1] + 20, f"{base}static/phone.html?shot&{quote(route)}"
    subprocess.run([exe, "--headless=new", "--hide-scrollbars", "--no-first-run", "--force-device-scale-factor=1",
                    f"--user-data-dir={tmp / ('profile-' + name)}", f"--window-size={w},{h}", f"--virtual-time-budget={wait}",
                    f"--screenshot={png}", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)
    out = ROOT / "var" / "shots"
    out.mkdir(parents=True, exist_ok=True)
    if not png.exists():
        return f"{name}: FAILED"
    if phone:
        from PIL import Image
        Image.open(png).crop((0, 0, *PHONE)).save(out / f"{name}.png")
    else:
        shutil.copy(png, out / f"{name}.png")
    return f"{name}.png {png.stat().st_size} bytes"


if __name__ == "__main__":
    args, size, wait = sys.argv[1:], "1280x720", "4000"
    if "--size" in args:
        i = args.index("--size"); size = args[i + 1]; del args[i:i + 2]
    if "--wait" in args:
        i = args.index("--wait"); wait = args[i + 1]; del args[i:i + 2]
    phone = "--phone" in args
    args = [a for a in args if a != "--phone"]
    jobs = [a.split("=", 1) for a in args]
    with ThreadPoolExecutor(max_workers=4) as ex:
        for line in ex.map(lambda j: shoot(j[0], j[1], size, wait, phone), jobs):
            print(line)


def sheet(names, out="sheet", cols=4):
    """Paste screenshots side by side: python -c "import scripts.shot as s; s.sheet([...])"."""
    from PIL import Image
    ims = [Image.open(ROOT / "var" / "shots" / f"{n}.png").convert("RGB") for n in names]
    w, h = ims[0].size
    rows = -(-len(ims) // cols)
    page = Image.new("RGB", (cols * (w + 10) - 10, rows * (h + 10) - 10), "#777")
    for i, im in enumerate(ims):
        page.paste(im, ((i % cols) * (w + 10), (i // cols) * (h + 10)))
    page.save(ROOT / "var" / "shots" / f"{out}.png")
