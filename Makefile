.PHONY: setup dev check live
PY := $(shell test -x .venv/bin/python && echo .venv/bin/python || echo python3)

setup:
	python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
	test -f .env || cp .env.example .env

dev:
	. .venv/bin/activate && uvicorn app.main:app --reload --port 8000

check:
	$(PY) -m compileall -q app
	$(PY) scripts/smoke.py
	$(PY) scripts/test_pipeline.py

live:
	$(PY) scripts/live_test.py
