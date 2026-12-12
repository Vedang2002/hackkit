import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
# anthropic | openai. Blank = whichever key is set (Anthropic wins if both are).
PROVIDER = (os.getenv("LLM_PROVIDER", "").strip().lower()
            or ("openai" if OPENAI_API_KEY and not ANTHROPIC_API_KEY else "anthropic"))
_DEFAULTS = {"anthropic": ("claude-sonnet-5-5", "claude-haiku-5-5"), "openai": ("gpt-6.1-terra", "gpt-6-luna")}
MODEL = os.getenv("MODEL") or _DEFAULTS[PROVIDER][0]            # reasoning, tool use
MODEL_FAST = os.getenv("MODEL_FAST") or _DEFAULTS[PROVIDER][1]  # bulk reading of scans / PDFs; set = MODEL if quality drops
DRY_RUN = not (OPENAI_API_KEY if PROVIDER == "openai" else ANTHROPIC_API_KEY)  # app still runs end to end without a key

# Langfuse tracing (technology partner). On when both keys are set; the SDK reads LANGFUSE_* from the environment.
LANGFUSE_ENABLED = bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))

DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
DB_PATH = Path(os.getenv("DB_PATH", ROOT / "app.db"))
BRIEF_PATH = ROOT / "docs" / "BRIEF.md"
PROMPT_PATH = ROOT / "app" / "prompts" / "system.md"

# Optional remote data source: a zip of everything, or a JSON file listing.
DATA_ARCHIVE_URL = os.getenv("DATA_ARCHIVE_URL", "")
DATA_API_TOKEN = os.getenv("DATA_API_TOKEN", "")
DATA_AUTH_HEADER = os.getenv("DATA_AUTH_HEADER", "Authorization")
DATA_AUTH_PREFIX = os.getenv("DATA_AUTH_PREFIX", "Bearer ")

WATCH_SECONDS = int(os.getenv("WATCH_SECONDS", "0"))  # 0 = off; e.g. 120 polls every 2 min
AUTO_RUN_ON_DROP = os.getenv("AUTO_RUN_ON_DROP", "false").lower() == "true"
DROP_AGENT_ROLE = os.getenv("DROP_AGENT_ROLE", "general")

MAX_AGENT_STEPS = int(os.getenv("MAX_AGENT_STEPS", "15"))
DAILY_TOKEN_CAP = int(os.getenv("DAILY_TOKEN_CAP", "3000000"))
DAILY_USD_CAP = float(os.getenv("DAILY_USD_CAP", "100"))  # stops model calls once today's spend (at list prices) reaches this
# Spend in the last 60 minutes, across every process of this app (server, test lab, scripts). Model calls stop at it.
HOURLY_USD_CAP = float(os.getenv("HOURLY_USD_CAP", "10"))
SPEND_LOG = ROOT / "var" / "spend.log"  # one line per model call: unix time, USD (list prices)

# Outgoing mail for approved actions. Unset = actions are logged, not sent.
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", SMTP_USER)

# Site visits: photo files live outside DATA_DIR so the kit's data sync does not treat them as data drops.
VISITS_DIR = Path(os.getenv("VISITS_DIR", ROOT / "var" / "visits"))
BRIEF_DATA_DIR = Path(os.getenv("BRIEF_DATA_DIR", ROOT / "brief"))  # organisers' example files (git-ignored)
STT_MODEL = os.getenv("STT_MODEL") or "gpt-4o-mini-transcribe"
TTS_MODEL = os.getenv("TTS_MODEL") or "gpt-4o-mini-tts"
TTS_VOICE = os.getenv("TTS_VOICE") or "alloy"
# OpenAI reasoning effort: none | low | medium | high. "none" halves the time per visit with no loss on our test visits.
REASONING_EFFORT = os.getenv("REASONING_EFFORT") or ("none" if PROVIDER == "openai" else "")
# Reasoning effort per kind of call (none | low | medium | high). Blank = REASONING_EFFORT, and blank there = model default.
EFFORT = {k: os.getenv(f"EFFORT_{k.upper()}", REASONING_EFFORT) for k in ("vision", "read", "audit", "judge", "fast")}
# USD per 1M tokens: input, cached input, output. From OpenAI's pricing page on 11 Dec 2026; used only to show what a visit costs.
PRICES = {"gpt-5.4": (2.5, .25, 15), "gpt-5.4-mini": (.75, .075, 4.5), "gpt-5.4-nano": (.2, .02, 1.25),
          "gpt-5.6-sol": (5, .5, 30), "gpt-5.6-terra": (2, .2, 12), "gpt-5.6-luna": (.2, .02, 1.2),
          "gpt-6-sol": (2, .2, 10), "gpt-6.1-sol": (2, .1, 10), "gpt-6.2-sol": (2, .1, 10),
          "gpt-6.1-terra": (1, .05, 5), "gpt-6-luna": (.1, .01, .5)}
PIPELINE_WORKERS = int(os.getenv("PIPELINE_WORKERS", "16"))  # model calls in parallel
# Which model does what. Measured on our own test visits (scripts/bench.sh, docs/DECISIONS.md, 11 Dec 22:20): the small
# model reads the conversation as well as the larger ones; photos, the audit and the flags get the mid-size model.
MODEL_VISION = os.getenv("MODEL_VISION") or MODEL  # reads each photo
MODEL_AUDIT = os.getenv("MODEL_AUDIT") or MODEL  # the sceptical second look at every answer: a different model than the reader
MODEL_READ = os.getenv("MODEL_READ") or MODEL  # reads the conversation, notes, messages. The fast model scored ~4 points lower on Reonic's transcripts (scripts/lab_run.py)
MODEL_JUDGE = os.getenv("MODEL_JUDGE") or MODEL  # settles disagreements between sources and writes the flags
MODEL_VOICE = os.getenv("MODEL_VOICE") or MODEL  # turns what the consultant says into field changes: these count as human answers
