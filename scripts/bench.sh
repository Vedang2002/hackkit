#!/usr/bin/env bash
# Compare model set-ups on our test visits:  scripts/bench.sh label=model [label=model ...]
# "label=model" uses that model for photos, conversation, audit and judging. For a mix, set the MODEL_* variables
# yourself and call:  python scripts/evaluate.py --label <label>.  VISITS="hoffmann garage" limits the visits; REASONING_EFFORT=none
cd "$(dirname "$0")/.." || exit 1
PY=.venv/Scripts/python.exe; [ -x "$PY" ] || PY=.venv/bin/python
for pair in "$@"; do
  label="${pair%%=*}"; model="${pair#*=}"
  echo "##### $label ($model)"
  MODEL="$model" MODEL_VISION="$model" MODEL_AUDIT="$model" MODEL_READ="$model" MODEL_JUDGE="$model" PYTHONUTF8=1 \
    "$PY" scripts/evaluate.py $VISITS --label "$label" 2>&1 | grep -E "^===|^  [A-Z]|Error|error" | cut -c1-230
done
