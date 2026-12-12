"""The only place that talks to the model. LLM_PROVIDER=anthropic|openai picks the backend.

The rest of the app always sees Anthropic-shaped responses (content blocks of type text / tool_use, stop_reason,
usage), so switching provider never touches agent.py or tools.py.
"""
import base64
import json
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
def span(name: str, as_type: str = "span", input=None, session_id: str | None = None, tags: list | None = None,
         metadata: dict | None = None):
    """A Langfuse observation around a pipeline step (no-op without Langfuse keys). Model calls made inside it
    nest under it. Yields an object with .update(output=...)."""
    if not config.LANGFUSE_ENABLED:
        yield NS(update=lambda **kw: None)
        return
    from langfuse import get_client, propagate_attributes

    attrs = {k: v for k, v in (("session_id", session_id), ("tags", tags)) if v}
    with get_client().start_as_current_observation(name=name, as_type=as_type, input=input, metadata=metadata) as obs:
        if attrs:
            with propagate_attributes(**attrs):
                yield obs
        else:
            yield obs


def flush() -> None:
    """Send buffered traces now (scripts call this before exiting)."""
    if config.LANGFUSE_ENABLED:
        from langfuse import get_client

        get_client().flush()


def trace_url() -> str:
    """Link to the Langfuse trace of the current span, or empty."""
    if not config.LANGFUSE_ENABLED:
        return ""
    from langfuse import get_client

    c = get_client()
    tid = c.get_current_trace_id()
    return c.get_trace_url(trace_id=tid) if tid else ""


def score_trace(name: str, value, comment: str = "") -> None:
    if config.LANGFUSE_ENABLED:
        from langfuse import get_client

        get_client().score_current_trace(name=name, value=value, comment=comment or None)


def in_context(fn):
    """Wrap fn so a thread pool runs it inside the caller's Langfuse span (copies contextvars)."""
    import contextvars

    ctx = contextvars.copy_context()
    return lambda *a, **kw: ctx.copy().run(fn, *a, **kw)


class BudgetExceeded(RuntimeError):
    pass


def _check_budget() -> None:
    u = store.usage_today()
    if u["input_tokens"] + u["output_tokens"] >= config.DAILY_TOKEN_CAP:
        raise BudgetExceeded("Today's token limit is used up. Raise DAILY_TOKEN_CAP in .env and restart the app, or wait until tomorrow.")
    if (u.get("usd") or 0) >= config.DAILY_USD_CAP:
        raise BudgetExceeded(f"Today's spend reached ${config.DAILY_USD_CAP:.2f}. Raise DAILY_USD_CAP in .env and restart the app, "
                             "or wait until tomorrow.")


check_budget = _check_budget  # callers ask before a run, so the user gets this message and not a failure deep inside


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

# ------------------------------------------------------------------ pipeline calls: one JSON object out
def _parse_json(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("no JSON object in the reply")
    data = json.loads(text[start:end + 1])
    if not isinstance(data, dict):
        raise ValueError("reply is not a JSON object")
    return data


SPENT: dict = {}  # model -> {calls, input, cached, output, reasoning}: what this process has used, for cost per visit
_spent_lock = __import__("threading").Lock()


def price(model: str, tin: int, cached: int, tout: int) -> float:
    """USD for one call at list price; 0 for a model we have no price for."""
    p = config.PRICES.get(model)
    return ((tin - cached) * p[0] + cached * p[1] + tout * p[2]) / 1e6 if p else 0.0


def _spend(model: str, tin: int, cached: int, tout: int, reasoning: int) -> None:
    with _spent_lock:
        s = SPENT.setdefault(model, {"calls": 0, "input": 0, "cached": 0, "output": 0, "reasoning": 0})
        for k, v in (("calls", 1), ("input", tin), ("cached", cached), ("output", tout), ("reasoning", reasoning)):
            s[k] += v or 0


def spent() -> dict:
    with _spent_lock:
        return {m: dict(v) for m, v in SPENT.items()}


def cost(after: dict, before: dict | None = None) -> dict:
    """USD and token totals between two spent() snapshots. Models without a known price are listed, not priced."""
    out = {"usd": 0.0, "input": 0, "cached": 0, "output": 0, "reasoning": 0, "calls": 0, "by_model": {}, "unpriced": []}
    for m, a in after.items():
        d = {k: a[k] - ((before or {}).get(m) or {}).get(k, 0) for k in a}
        if not d["calls"]:
            continue
        usd = price(m, d["input"], d["cached"], d["output"])
        if m not in config.PRICES:
            out["unpriced"].append(m)
        out["by_model"][m] = {**d, "usd": round(usd, 4)}
        out["usd"] += usd
        for k in ("input", "cached", "output", "reasoning", "calls"):
            out[k] += d[k]
    out["usd"] = round(out["usd"], 4)
    return out


def json_call(system: str, user: str, images: list | None = None, model: str | None = None,
              max_tokens: int = 1500, meta: dict | None = None, effort: str | None = None) -> dict:
    """One model call that must answer with a JSON object. `images` are JPEG bytes. Retries once if the reply
    does not parse. `meta`, if given, receives model, tokens and seconds for the trace."""
    import time
    if config.DRY_RUN:
        raise RuntimeError("DRY_RUN: set OPENAI_API_KEY or ANTHROPIC_API_KEY in .env")
    _check_budget()
    model, t0, tin, tout = model or config.MODEL, time.time(), 0, 0
    pics = [base64.standard_b64encode(i).decode() for i in images or []]
    for attempt in (1, 2):
        if config.PROVIDER == "openai":
            content = [{"type": "text", "text": user}] + [
                {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{p}"}} for p in pics]
            kwargs = dict(model=model, response_format={"type": "json_object"}, max_completion_tokens=max_tokens * 4,
                          messages=[{"role": "system", "content": system}, {"role": "user", "content": content}])
            if effort or config.REASONING_EFFORT:
                kwargs["reasoning_effort"] = effort or config.REASONING_EFFORT
            if config.LANGFUSE_ENABLED:
                kwargs["name"] = (meta or {}).get("step") or "json_call"
            r = _client.chat.completions.create(**kwargs)
            text = r.choices[0].message.content or ""
            a, b = r.usage.prompt_tokens or 0, r.usage.completion_tokens or 0
            hit = getattr(getattr(r.usage, "prompt_tokens_details", None), "cached_tokens", 0) or 0
            _spend(model, a, hit, b, getattr(getattr(r.usage, "completion_tokens_details", None), "reasoning_tokens", 0) or 0)
        else:
            content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": p}}
                       for p in pics] + [{"type": "text", "text": user}]
            r = _client.messages.create(model=model, max_tokens=max_tokens, messages=[{"role": "user", "content": content}],
                                        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}])
            text = "".join(b.text for b in r.content if b.type == "text")
            a, b = r.usage.input_tokens or 0, r.usage.output_tokens or 0
            hit = getattr(r.usage, "cache_read_input_tokens", 0) or 0
            _spend(model, a, hit, b, 0)
        store.add_usage(a, b, price(model, a, hit, b))
        tin, tout = tin + a, tout + b
        try:
            data = _parse_json(text)
            break
        except ValueError:
            if attempt == 2:
                raise
    if meta is not None:
        meta.update(model=model, input_tokens=tin, output_tokens=tout, seconds=round(time.time() - t0, 1))
    return data


def transcribe(audio: bytes, mime: str = "audio/webm") -> str:
    """Speech to text for voice notes and voice corrections."""
    if config.DRY_RUN or config.PROVIDER != "openai":
        raise RuntimeError("Speech-to-text needs OPENAI_API_KEY (LLM_PROVIDER=openai).")
    _check_budget()
    ext = {"audio/webm": "webm", "audio/mp4": "m4a", "audio/mpeg": "mp3", "audio/wav": "wav", "audio/ogg": "ogg",
           "audio/x-m4a": "m4a"}.get(mime.split(";")[0].strip(), "webm")
    r = _client.audio.transcriptions.create(model=config.STT_MODEL, file=(f"note.{ext}", audio, mime.split(";")[0]))
    return (getattr(r, "text", "") or "").strip()
