"""Turn a conversation written as plain text into Reonic's transcript format (transcript.json).

  python scripts/make_transcript.py tests/visits/<name>/transcript.txt

One line per thing said:  `1: Hello, Mr. Aydin?`  The number is the speaker ("Speaker 1"); names are never given,
as in the real data. `# meeting: <title>` sets the meeting name, `+20` is a pause of 20 seconds (walking to another
room), other lines starting with # are comments. Times are made up from the length of what is said.
"""
import json
import re
import sys
from pathlib import Path


def convert(text: str) -> dict:
    name, t, segments = "Site visit", 3.0, []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.lower().startswith("# meeting:"):
            name = line.split(":", 1)[1].strip()
        elif line.startswith("#"):
            continue
        elif re.fullmatch(r"\+\d+", line):
            t += int(line[1:])
        else:
            m = re.match(r"(\d+)\s*:\s*(.+)", line)
            if not m:
                raise ValueError(f"cannot read this line: {line[:60]}")
            segments.append({"timeSeconds": round(t, 1), "speaker": f"Speaker {m.group(1)}", "text": m.group(2).strip()})
            t += 0.9 + 0.36 * len(m.group(2).split())
    return {"meetingName": name, "segments": segments}


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        src = Path(arg)
        out = convert(src.read_text(encoding="utf-8"))
        src.with_suffix(".json").write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        last = out["segments"][-1]
        print(f'{src.with_suffix(".json")}: {len(out["segments"])} lines, {last["timeSeconds"] / 60:.0f} min, '
              f'{len({s["speaker"] for s in out["segments"]})} speakers')
