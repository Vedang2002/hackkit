"""The only place that talks to the model. LLM_PROVIDER=anthropic|openai picks the backend.

The rest of the app always sees Anthropic-shaped responses (content blocks of type text / tool_use, stop_reason,
usage), so switching provider never touches agent.py or tools.py.
"""
import base64
import json
import os
import mimetypes
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace as NS

from . import config, store

_client = None
if not config.DRY_RUN:
    if config.PROVIDER == "openai":
        if config.LANGFUSE_ENABLED:
            # Drop-in client: every call shows up as a generation in Langfuse (tokens, cost, latency, images).
            from langfuse.openai import OpenAI
        else:
            from openai import OpenAI

        _client = OpenAI(api_key=config.OPENAI_API_KEY)
    else:
        import anthropic

        _client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)


@contextmanager
def span(name: str, as_type: str = "span", input=None, session_id: str | None = None, tags: list | None = None):
    """A Langfuse observation around a pipeline step (no-op without Langfuse keys). Model calls made inside it
    nest under it. as_type: span | agent | tool | retriever | evaluator | chain. Yields obj with .update(output=...)."""
    if not config.LANGFUSE_ENABLED:
        yield NS(update=lambda **kw: None)
        return
    from langfuse import get_client, propagate_attributes

    attrs = {k: v for k, v in (("session_id", session_id), ("tags", tags)) if v}
    with get_client().start_as_current_observation(name=name, as_type=as_type, input=input) as obs:
        if attrs:
            with propagate_attributes(**attrs):
                yield obs
        else:
            yield obs


def flush() -> None:
    """Send buffered traces now (scripts and the Visit Lab call this before exiting)."""
    if config.LANGFUSE_ENABLED:
        from langfuse import get_client

        get_client().flush()


class BudgetExceeded(RuntimeError):
    pass


def _check_budget() -> None:
    u = store.usage_today()
    if u["input_tokens"] + u["output_tokens"] >= config.DAILY_TOKEN_CAP:
        raise BudgetExceeded("Daily token cap reached (DAILY_TOKEN_CAP).")


def chat(system: str, messages: list, tools: list | None = None, max_tokens: int = 2048, model: str | None = None):
    """One model call. Returns the raw response (content blocks, stop_reason, usage)."""
    if config.DRY_RUN:
        raise RuntimeError("DRY_RUN: set ANTHROPIC_API_KEY or OPENAI_API_KEY in .env")
    _check_budget()
    if config.PROVIDER == "openai":
        return _openai_chat(system, messages, tools, max_tokens, model)
    # Prompt caching: system prompt + tool list are identical on every step of a run, so cache them.
    sys_blocks = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
    kwargs = dict(model=model or config.MODEL, system=sys_blocks, messages=messages, max_tokens=max_tokens)
    if tools:
        tools = [dict(t) for t in tools]
        tools[-1]["cache_control"] = {"type": "ephemeral"}
        kwargs["tools"] = tools
    resp = _client.messages.create(**kwargs)
    u = resp.usage
    cached = (getattr(u, "cache_creation_input_tokens", 0) or 0) + (getattr(u, "cache_read_input_tokens", 0) or 0)
    store.add_usage(u.input_tokens + cached, u.output_tokens)
    return resp


# ------------------------------------------------------------------ OpenAI adapter
def _get(block, key):
    return block.get(key) if isinstance(block, dict) else getattr(block, key, None)


def to_openai_messages(system: str, messages: list) -> list:
    """Anthropic-style history (what agent.py keeps) -> Chat Completions messages."""
    out = [{"role": "system", "content": system}]
    for m in messages:
        content = m["content"]
        if isinstance(content, str):
            out.append({"role": m["role"], "content": content})
            continue
        if m["role"] == "assistant":
            text = "".join(_get(b, "text") or "" for b in content if _get(b, "type") == "text")
            calls = [{"id": _get(b, "id"), "type": "function",
                      "function": {"name": _get(b, "name"), "arguments": json.dumps(_get(b, "input") or {})}}
                     for b in content if _get(b, "type") == "tool_use"]
            msg = {"role": "assistant", "content": text or None}
            if calls:
                msg["tool_calls"] = calls
            out.append(msg)
            continue
        parts = []
        for b in content:
            kind = _get(b, "type")
            if kind == "tool_result":
                c = _get(b, "content")
                out.append({"role": "tool", "tool_call_id": _get(b, "tool_use_id"),
                            "content": c if isinstance(c, str) else json.dumps(c, default=str)})
            elif kind == "text":
                parts.append({"type": "text", "text": _get(b, "text")})
            elif kind == "image":
                src = _get(b, "source")
                parts.append({"type": "image_url",
                              "image_url": {"url": f"data:{src['media_type']};base64,{src['data']}"}})
            elif kind == "document":
                src = _get(b, "source")
                parts.append({"type": "file", "file": {"filename": "document.pdf",
                                                       "file_data": f"data:{src['media_type']};base64,{src['data']}"}})
        if parts:
            out.append({"role": "user", "content": parts})
    return out


def from_openai_response(resp) -> NS:
    """Chat Completions response -> Anthropic-shaped object the agent loop understands."""
    choice = resp.choices[0]
    msg = choice.message
    blocks = []
    if msg.content:
        blocks.append(NS(type="text", text=msg.content))
    for tc in msg.tool_calls or []:
        fn = getattr(tc, "function", None)
        if fn is None:
            continue
        try:
            args = json.loads(fn.arguments or "{}")
        except json.JSONDecodeError:
            args = {"_unparseable_arguments": fn.arguments}
        blocks.append(NS(type="tool_use", id=tc.id, name=fn.name, input=args))
    if any(b.type == "tool_use" for b in blocks):
        stop = "tool_use"
    elif choice.finish_reason == "length":
        stop = "max_tokens"
    else:
        stop = "end_turn"
    u = resp.usage
    usage = NS(input_tokens=getattr(u, "prompt_tokens", 0) or 0, output_tokens=getattr(u, "completion_tokens", 0) or 0)
    return NS(content=blocks, stop_reason=stop, usage=usage)


def _openai_chat(system, messages, tools, max_tokens, model):
    kwargs = dict(model=model or config.MODEL, messages=to_openai_messages(system, messages),
                  # reasoning models spend part of this budget thinking; leave them room
                  max_completion_tokens=max_tokens * 4)
    if tools:
        kwargs["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                              "parameters": t["input_schema"]}} for t in tools]
    resp = from_openai_response(_client.chat.completions.create(**kwargs))
    store.add_usage(resp.usage.input_tokens, resp.usage.output_tokens)
    return resp


# ------------------------------------------------------------------ helpers
def ask(prompt: str, system: str = "Be precise and brief.", max_tokens: int = 1024) -> str:
    resp = chat(system, [{"role": "user", "content": prompt}], max_tokens=max_tokens)
    return "".join(b.text for b in resp.content if b.type == "text")


def read_document(path: Path, question: str) -> str:
    """Send a PDF or image to the model (vision) and ask about it. Use for scans, handwriting, foreign languages."""
    if config.DRY_RUN:
        return f"[dry run] would read {path.name} for: {question}"
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    data = base64.standard_b64encode(path.read_bytes()).decode()
    if mime == "application/pdf":
        block = {"type": "document", "source": {"type": "base64", "media_type": mime, "data": data}}
    elif mime in ("image/png", "image/jpeg", "image/gif", "image/webp"):
        block = {"type": "image", "source": {"type": "base64", "media_type": mime, "data": data}}
    else:
        raise ValueError(f"read_document supports PDF and images, not {mime}")
    content = [block, {"type": "text", "text": question +
                       "\nQuote exact numbers and note anything crossed out, handwritten or unclear."}]
    key = (path.resolve(), path.stat().st_mtime, question)
    if key in _doc_cache:  # same file, same question: don't pay twice
        return _doc_cache[key]
    resp = chat("You read documents exactly: lab reports, plots, tables, scans. Never guess a number.",
                [{"role": "user", "content": content}], max_tokens=2048, model=config.MODEL_FAST)
    _doc_cache[key] = "".join(b.text for b in resp.content if b.type == "text")
    return _doc_cache[key]


_doc_cache: dict = {}


# ------------------------------------------------------------------ structured calls (pipeline steps)
import hashlib
import sqlite3
import threading

_cache_lock = threading.Lock()
CACHE_PATH = config.ROOT / "llm_cache.db"


def _cache_get(key: str):
    with _cache_lock, sqlite3.connect(CACHE_PATH) as c:
        c.execute("CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, v TEXT)")
        row = c.execute("SELECT v FROM cache WHERE k=?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def _cache_put(key: str, value) -> None:
    with _cache_lock, sqlite3.connect(CACHE_PATH) as c:
        c.execute("CREATE TABLE IF NOT EXISTS cache (k TEXT PRIMARY KEY, v TEXT)")
        c.execute("INSERT OR REPLACE INTO cache VALUES (?,?)", (key, json.dumps(value)))


def image_part(path: Path, detail: str = "high") -> dict:
    """An image for json_call's user content."""
    mime = mimetypes.guess_type(path.name)[0] or "image/jpeg"
    data = base64.standard_b64encode(path.read_bytes()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}", "detail": detail}}


def json_call(name: str, system: str, user: str | list, schema: dict, model: str | None = None,
              max_tokens: int = 4000, use_cache: bool = True) -> dict:
    """One model call that must return JSON matching `schema` (strict). Cached by input hash, so lab reruns
    only pay for steps whose inputs changed. `name` labels the generation in Langfuse (e.g. 'transcript-claims')."""
    model = model or config.MODEL
    content = user if isinstance(user, list) else [{"type": "text", "text": user}]
    key = hashlib.sha256(json.dumps([name, model, system, content, schema], sort_keys=True).encode()).hexdigest()
    if use_cache and os.getenv("LLM_CACHE", "1") != "0" and (hit := _cache_get(key)) is not None:
        with span(f"{name} (cached)", input={"cache": key[:12]}) as s:
            s.update(output=hit)
        return hit
    if config.DRY_RUN:
        raise RuntimeError("DRY_RUN: no model key")
    _check_budget()
    if config.PROVIDER != "openai":
        raise NotImplementedError("json_call is implemented for OpenAI; add an Anthropic branch here if switching.")
    kwargs = dict(model=model, max_completion_tokens=max_tokens * 4,
                  messages=[{"role": "system", "content": system}, {"role": "user", "content": content}],
                  response_format={"type": "json_schema",
                                   "json_schema": {"name": name.replace("-", "_")[:60], "strict": True, "schema": schema}})
    if config.LANGFUSE_ENABLED:
        kwargs["name"] = name
    # a hung request must not stall a visit: short timeout, then retry (seen once: one call hung ~600 s)
    timeout = float(os.getenv("LLM_TIMEOUT", "120"))
    for attempt in range(3):
        try:
            resp = _client.chat.completions.create(**kwargs, timeout=timeout)
            break
        except Exception as e:   # timeouts and transient API errors
            if attempt == 2 or not any(w in type(e).__name__ for w in ("Timeout", "Connection", "RateLimit", "InternalServer")):
                raise
            with span(f"{name} retry {attempt + 1}", input={"error": f"{type(e).__name__}: {str(e)[:200]}"}):
                pass
    u = resp.usage
    store.add_usage(getattr(u, "prompt_tokens", 0) or 0, getattr(u, "completion_tokens", 0) or 0)
    out = json.loads(resp.choices[0].message.content)
    if use_cache:
        _cache_put(key, out)
    return out


def transcribe(audio_path: Path, model: str = "gpt-4o-transcribe") -> dict:
    """Speech-to-text with segment timestamps when the model provides them."""
    with open(audio_path, "rb") as f:
        r = _client.audio.transcriptions.create(model=model, file=f, response_format="json")
    return {"text": r.text}


def speak(text: str, out_path: Path, model: str = "gpt-4o-mini-tts", voice: str = "alloy") -> Path:
    """Text-to-speech to an mp3 file (the copilot's spoken prompt)."""
    with _client.audio.speech.with_streaming_response.create(model=model, voice=voice, input=text) as r:
        r.stream_to_file(out_path)
    return out_path


def parallel(fn, items, workers: int = 8) -> list:
    """Map fn over items in threads, keeping the current Langfuse span as parent (copies contextvars per task)."""
    import contextvars
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=max(1, min(workers, len(items) or 1))) as ex:
        futs = [ex.submit(contextvars.copy_context().run, fn, it) for it in items]
        return [f.result() for f in futs]


def score_trace(name: str, value, comment: str = "") -> None:
    """Attach a score to the current Langfuse trace (lab metrics: accuracy, invented answers, cost)."""
    if config.LANGFUSE_ENABLED:
        from langfuse import get_client

        get_client().score_current_trace(name=name, value=value, comment=comment or None)


def current_trace_url() -> str:
    if not config.LANGFUSE_ENABLED:
        return ""
    from langfuse import get_client

    c = get_client()
    tid = c.get_current_trace_id()
    return c.get_trace_url(trace_id=tid) if tid else ""


def generate_image(prompt: str, out_path: Path, size: str = "1024x1536", model: str = "gpt-image-2",
                   quality: str | None = None) -> Path:
    """Text-to-image (test photos and demo posters). Saves a PNG. quality: low|medium|high (cost) or None = default."""
    kw = {"quality": quality} if quality else {}
    r = _client.images.generate(model=model, prompt=prompt, size=size, n=1, **kw)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(base64.b64decode(r.data[0].b64_json))
    return out_path


# ---------------------------------------------------------------- Langfuse datasets + experiments (lab)
def lf_client():
    """The Langfuse client, or None without keys. Only for datasets/experiments; tracing goes through span()."""
    if not config.LANGFUSE_ENABLED:
        return None
    from langfuse import get_client
    return get_client()


def lf_dataset(name: str, items: list[dict], description: str = "") -> None:
    """Create or update a dataset; items: [{"id", "input", "expected_output", "metadata"}] (id makes it idempotent)."""
    lf = lf_client()
    if not lf:
        return
    try:
        lf.create_dataset(name=name, description=description)
    except Exception:
        pass   # exists
    for it in items:
        lf.create_dataset_item(dataset_name=name, id=it["id"], input=it["input"],
                               expected_output=it.get("expected_output"), metadata=it.get("metadata"))
    lf.flush()


def lf_experiment(dataset: str, name: str, task, evaluators: list, run_evaluators: list | None = None,
                  description: str = "", metadata: dict | None = None):
    """Run task over every item of a Langfuse dataset, score with evaluators; shows up under the dataset's runs."""
    lf = lf_client()
    if not lf:
        raise RuntimeError("Langfuse keys missing")
    ds = lf.get_dataset(dataset)
    res = lf.run_experiment(name=name, run_name=name, description=description, data=ds.items, task=task,
                            evaluators=evaluators, run_evaluators=run_evaluators or [], max_concurrency=3,
                            metadata=metadata)
    lf.flush()
    return res
