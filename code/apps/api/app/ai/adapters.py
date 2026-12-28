from __future__ import annotations

import json
import logging
import os
import re
import asyncio
import time
from collections.abc import AsyncIterator
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.ai.registry import get_model, mark_down, provider_configured, provider_key
from app.config import get_settings

logger = logging.getLogger(__name__)



# Effort, like Claude's: more effort lets the model think and write longer, so it uses the limits faster.
# None keeps each provider's normal budget (medium).
EFFORT_OUTPUT_TOKENS = {"low": 2048, "medium": None, "high": 16000, "max": 32000}
OUTPUT_TOKENS: ContextVar[int | None] = ContextVar("saker_output_tokens", default=None)


EFFORT: ContextVar[str | None] = ContextVar("saker_effort", default=None)
AGENT_OUTPUT_TOKENS = 32_000  # one step can write a whole file, and thinking counts as output too
MODEL_TIMEOUT = httpx.Timeout(600, connect=15)  # a long step can take minutes before the answer arrives


def set_effort(effort: str | None, *, agent: bool = False) -> None:
    chosen = effort if effort in EFFORT_OUTPUT_TOKENS else "medium"
    EFFORT.set(chosen)
    tokens = EFFORT_OUTPUT_TOKENS[chosen]
    # An agent's step is never cut short to save tokens: a file saved half-written costs far more than it saves.
    OUTPUT_TOKENS.set(max(tokens or 0, AGENT_OUTPUT_TOKENS) if agent else tokens)


def _anthropic_limits() -> dict[str, Any]:
    """Room for the answer, plus Claude's thinking (always on, and part of max_tokens), and how hard to think."""
    out: dict[str, Any] = {"max_tokens": (OUTPUT_TOKENS.get() or 8192) + 8000}
    if EFFORT.get():
        out["output_config"] = {"effort": EFFORT.get()}
    return out


@dataclass
class CompletionResult:
    text: str
    model_id: str
    tokens_in: int
    tokens_out: int
    provider: str
    raw: dict[str, Any] | None = None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    # The answer hit its length limit, so its end (and the last tool call) is missing.
    truncated: bool = False
    # Claude's own turn as it came back (thinking, text, tool calls with ids), so the next step can send it back
    # unchanged with the tool results paired by id: {"provider": "anthropic", "model": name, "content": [...]}.
    native: dict[str, Any] | None = None


class ProviderError(RuntimeError):
    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


def _split_model(model_id: str) -> tuple[str, str]:
    if ":" not in model_id:
        raise ProviderError(f"Invalid model id: {model_id}")
    provider, name = model_id.split(":", 1)
    return provider, name


def _api_tool_name(name: str) -> str:
    """Providers reject ':' in function names — map mcp:server:tool → mcp__server__tool."""
    return str(name).replace(":", "__")


def _from_api_tool_name(name: str, reverse: dict[str, str]) -> str:
    return reverse.get(name, name.replace("__", ":") if name.startswith("mcp__") else name)


_JSON_TYPES = {"string", "integer", "number", "boolean", "array", "object", "null"}
_TYPE_ALIASES = {
    "str": "string", "text": "string", "int": "integer", "float": "number", "double": "number",
    "bool": "boolean", "list": "array", "dict": "object", "map": "object",
}


def _property_schema(value: Any) -> dict[str, Any]:
    """Turn one property definition into a valid JSON Schema."""
    if isinstance(value, str):
        word = value.strip().lower().split()[0] if value.strip() else "string"
        t = _TYPE_ALIASES.get(word, word)
        if t in _JSON_TYPES:
            return {"type": t} if t != "array" else {"type": "array", "items": {}}
        return {"type": "string", "description": value[:200]}
    if not isinstance(value, dict):
        return {}
    out = dict(value)
    out.pop("nullable", None)
    if out.get("required") is True or out.get("required") is False:
        out.pop("required")
    t = out.get("type")
    if isinstance(t, str):
        t = _TYPE_ALIASES.get(t.lower(), t.lower())
        if value.get("nullable") is True and t != "null":
            out["type"] = [t, "null"]
        elif t in _JSON_TYPES:
            out["type"] = t
        else:
            out.pop("type")
    if out.get("type") == "object" or "properties" in out:
        return _object_schema(out)
    if out.get("type") == "array" and "items" in out:
        out["items"] = _property_schema(out["items"])
    return out


def _object_schema(schema: dict[str, Any]) -> dict[str, Any]:
    out = dict(schema)
    out["type"] = "object"
    props = out.get("properties")
    if not isinstance(props, dict):
        props = {}
    fixed_props = {str(k): _property_schema(v) for k, v in props.items()}
    out["properties"] = fixed_props
    # draft-04 style `required: true` on properties → object-level list
    req = out.get("required")
    req_list = [r for r in req if isinstance(r, str) and r in fixed_props] if isinstance(req, list) else []
    for k, v in props.items():
        if isinstance(v, dict) and v.get("required") is True and k not in req_list:
            req_list.append(str(k))
    if req_list:
        out["required"] = req_list
    else:
        out.pop("required", None)
    return out


def normalize_tool_schema(params: Any) -> dict[str, Any]:
    """Return a JSON Schema (draft 2020-12) object schema that Anthropic, OpenAI and Google accept.

    Accepts proper schemas, MCP inputSchemas, and the shorthand {"path": "string"}.
    """
    if not isinstance(params, dict) or not params:
        return {"type": "object", "properties": {}}
    if "type" not in params and "properties" not in params:
        # shorthand: {"name": "string", ...}
        return _object_schema({"properties": params})
    return _object_schema(params)


# ---- Images in messages: a message may carry "images": [{"media_type", "data" (base64)}] next to its text.

def _openai_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for m in messages:
        imgs = m.get("images") or []
        if imgs and m["role"] == "user":
            content: Any = [{"type": "text", "text": m["content"]}] + [
                {"type": "image_url", "image_url": {"url": f"data:{i['media_type']};base64,{i['data']}"}} for i in imgs
            ]
        else:
            content = m["content"]
        out.append({"role": m["role"], "content": content})
    return out


# What a cached input token costs, as a share of the normal input price (each provider's published discount).
CACHED_PRICE = {"openai": 0.1, "xai": 0.25, "google": 0.25}


def cached_billed_input(total: int, cached: int, share: float) -> int:
    """Input tokens counted toward the person's plan: cached ones at their (much lower) real price."""
    cached = max(0, min(cached, total))
    return int(round(total - cached + cached * share))


def anthropic_billed_input(usage: dict[str, Any]) -> int:
    """Anthropic reports fresh, cache-read and cache-written input apart: reads cost a tenth, writes a quarter more."""
    fresh = int(usage.get("input_tokens") or 0)
    read = int(usage.get("cache_read_input_tokens") or 0)
    written = int(usage.get("cache_creation_input_tokens") or 0)
    return int(round(fresh + read * 0.1 + written * 1.25))


def _cache_last(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Mark the end of the conversation so far as a cache point."""
    if not messages:
        return messages
    last = dict(messages[-1])
    content = last.get("content")
    if isinstance(content, str):
        if not content:
            return messages
        content = [{"type": "text", "text": content}]
    if isinstance(content, list) and content and isinstance(content[-1], dict):
        last["content"] = [*content[:-1], {**content[-1], "cache_control": {"type": "ephemeral"}}]
    return [*messages[:-1], last]


# Claude thinks before each step. Its turn (thinking, text and tool calls) goes back unchanged on the next step, with
# each tool result paired to its call by id, so every step builds on the reasoning before it instead of working the
# plan out again from a JSON blob. When something earlier changes on purpose (older steps shortened), the API drops
# only the thinking that no longer fits instead of refusing the request.
THINKING_BETA = "thinking-binding-controls-2026-08-01"
KEEP_THINKING_BODY = {"thinking": {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "drop_block"}}}
THINKING_BLOCKS = {"thinking", "redacted_thinking"}
THINKING_PAUSE_SECONDS = 3600
_thinking_paused_until = 0.0


def keeps_thinking() -> bool:
    """Whether Claude requests send earlier thinking back (SAKER_KEEP_THINKING=0 turns it off; paused after a refusal)."""
    if os.getenv("SAKER_KEEP_THINKING", "1").strip().lower() in {"0", "false", "no", "off"}:
        return False
    return time.monotonic() >= _thinking_paused_until


def _about_thinking(text: str) -> bool:
    low = text.lower()
    return any(word in low for word in ("thinking", "block_binding", "anthropic-beta", "beta", "signature"))


def _pause_keeping_thinking(reason: str) -> None:
    global _thinking_paused_until
    _thinking_paused_until = time.monotonic() + THINKING_PAUSE_SECONDS
    logger.warning("Claude turned down kept thinking (%s); sending steps without it for an hour", " ".join(reason.split())[:300])


def _native_pair(turn: dict[str, Any], results: dict[str, Any] | None, tool_names: set[str]) -> bool:
    """Whether Claude's turn and the tool results after it can go back as native tool calls and results."""
    native = turn.get("_native")
    if not isinstance(native, dict) or native.get("provider") != "anthropic" or turn.get("_compacted"):
        return False
    if not results or results.get("role") != "user" or results.get("_compacted") or not results.get("_results"):
        return False
    uses = [b for b in native.get("content") or [] if isinstance(b, dict) and b.get("type") == "tool_use"]
    ids = [str(r.get("id") or "") for r in results["_results"]]
    if not uses or [str(b.get("id") or "") for b in uses] != ids:
        return False
    return all(str(b.get("name") or "") in tool_names for b in uses)


def _image_blocks(images: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{"type": "image", "source": {"type": "base64", "media_type": i["media_type"], "data": i["data"]}} for i in images]


def _anthropic_messages(
    messages: list[dict[str, Any]],
    *,
    tool_names: set[str] | None = None,
    model: str | None = None,
    thinking: bool = False,
) -> list[dict[str, Any]]:
    """Saker's provider-neutral conversation in Claude's format. Claude's own earlier turns go back as it sent them
    (tool calls paired with their results by id) when the tools still match; its thinking only to the same model and
    only when `thinking` is on. Anything else goes as text, exactly as other providers see it."""
    turns = [m for m in messages if m["role"] != "system"]
    names = tool_names or set()
    out = []
    paired = False
    for index, m in enumerate(turns):
        imgs = m.get("images") or []
        if m["role"] == "assistant" and names and _native_pair(m, turns[index + 1] if index + 1 < len(turns) else None, names):
            native = m["_native"]
            keep = thinking and native.get("model") == model
            blocks = [dict(b) for b in native["content"] if keep or b.get("type") not in THINKING_BLOCKS]
            out.append({"role": "assistant", "content": blocks})
            paired = True
            continue
        if paired and m["role"] == "user":
            paired = False
            content = [{"type": "tool_result", "tool_use_id": r["id"], "content": str(r.get("text") or "(no output)")}
                       for r in m["_results"]]
            text = str(m.get("content") or "")
            prefix = str(m.get("_results_text") or "")
            extra = text[len(prefix):].strip() if prefix and text.startswith(prefix) else ""
            content += _image_blocks(imgs)
            content.append({"type": "text", "text": "Continue, or finish with a summary for the person."
                            + (f"\n\n{extra}" if extra else "")})
            out.append({"role": "user", "content": content})
            continue
        paired = False
        if imgs and m["role"] == "user":
            content: Any = _image_blocks(imgs) + [{"type": "text", "text": m["content"] or "(image)"}]
        else:
            content = m["content"]
        out.append({"role": m["role"], "content": content})
    return out


def _google_system(messages: list[dict[str, Any]]) -> dict[str, Any] | None:
    """System messages go to Gemini's systemInstruction rather than into the conversation."""
    text = "\n\n".join(str(m["content"]) for m in messages if m["role"] == "system" and m.get("content"))
    return {"parts": [{"text": text}]} if text else None


def _google_contents(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    contents = []
    for m in messages:
        if m["role"] == "system":
            continue
        role = "user" if m["role"] != "assistant" else "model"
        parts: list[dict[str, Any]] = [{"text": m["content"]}]
        for i in (m.get("images") or []) if role == "user" else []:
            parts.append({"inline_data": {"mime_type": i["media_type"], "data": i["data"]}})
        contents.append({"role": role, "parts": parts})
    return contents


def _build_name_map(tools: list[dict[str, Any]] | None) -> dict[str, str]:
    reverse: dict[str, str] = {}
    for t in tools or []:
        fn = t.get("function") if isinstance(t, dict) else None
        if isinstance(fn, dict) and fn.get("name"):
            original = str(fn["name"])
            reverse[_api_tool_name(original)] = original
        elif isinstance(t, dict) and t.get("name"):
            original = str(t["name"])
            reverse[_api_tool_name(original)] = original
    return reverse


def _openai_tools_payload(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    if not tools:
        return None
    out: list[dict[str, Any]] = []
    for t in tools:
        fn = t.get("function") if t.get("type") == "function" else t
        if not isinstance(fn, dict):
            continue
        name = str(fn.get("name") or "").strip()
        if not name:
            continue
        params = normalize_tool_schema(fn.get("parameters"))
        out.append(
            {
                "type": "function",
                "function": {
                    "name": _api_tool_name(name),
                    "description": str(fn.get("description") or "")[:400],
                    "parameters": params,
                },
            }
        )
    return out[:48] or None


def _anthropic_tools_payload(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    openai_like = _openai_tools_payload(tools)
    if not openai_like:
        return None
    out = []
    for t in openai_like:
        fn = t["function"]
        out.append(
            {
                "name": fn["name"],
                "description": fn.get("description") or "",
                "input_schema": fn.get("parameters") or {"type": "object", "properties": {}},
            }
        )
    return out


def _parse_openai_tool_calls(message: dict[str, Any], reverse: dict[str, str]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for tc in message.get("tool_calls") or []:
        if not isinstance(tc, dict):
            continue
        fn = tc.get("function") or {}
        raw_name = str(fn.get("name") or "")
        name = _from_api_tool_name(raw_name, reverse)
        args_raw = fn.get("arguments") or "{}"
        try:
            args = json.loads(args_raw) if isinstance(args_raw, str) else (args_raw or {})
        except json.JSONDecodeError:
            args = {}
        if not isinstance(args, dict):
            args = {}
        calls.append({"name": name, "args": args})
    return calls


def _parse_anthropic_tool_calls(parts: list[Any], reverse: dict[str, str]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for p in parts or []:
        if not isinstance(p, dict) or p.get("type") != "tool_use":
            continue
        name = _from_api_tool_name(str(p.get("name") or ""), reverse)
        args = p.get("input") if isinstance(p.get("input"), dict) else {}
        calls.append({"name": name, "args": args, "id": str(p.get("id") or "")})
    return calls


async def complete(
    model_id: str,
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.2,
    tools: list[dict[str, Any]] | None = None,
) -> CompletionResult:
    """Single-shot completion. Retries are handled by complete_with_fallback across models."""
    spec = get_model(model_id)
    if not spec:
        raise ProviderError(f"Unknown model: {model_id}")
    if not provider_configured(spec.provider):
        raise ProviderError(f"Provider {spec.provider} is not configured (missing API key)")

    provider, name = _split_model(model_id)
    messages = clean_messages(messages)
    tools, original_names = clean_tools(tools)
    try:
        if provider in OPENAI_STYLE:
            result = await _openai_chat(model_id, name, messages, temperature, tools=tools, provider=provider)
        elif provider == "anthropic":
            result = await _anthropic_chat(model_id, name, messages, temperature, tools=tools)
        elif provider == "google":
            result = await _google_chat(model_id, name, messages, temperature, tools=tools)
        else:
            raise ProviderError(f"No adapter for provider {provider}")
    except httpx.TimeoutException as exc:
        # The provider already kept us waiting the full timeout: go straight to the next model.
        logger.warning("model call timed out model=%s: %r", model_id, exc)
        raise ProviderError(f"{provider} network error: {type(exc).__name__}") from exc
    except httpx.TransportError as exc:
        # A dropped connection is the provider failing, like a 5xx: retry, then use the next model.
        logger.warning("model call network error model=%s: %r", model_id, exc)
        raise ProviderError(f"{provider} network error: {type(exc).__name__}", retryable=True) from exc
    except ProviderError as exc:
        # Keep the provider's own words in the logs: the screen only shows a plain sentence.
        logger.warning("model call failed model=%s tools=%d messages=%d: %s", model_id, len(tools or []), len(messages), exc)
        raise
    for call in result.tool_calls:
        call["name"] = original_names.get(call["name"], call["name"])
    return result


# ---- Request cleaning: one bad file name or tool from a connected server must not break every model call.

_TOOL_NAME_RE = re.compile(r"[^a-zA-Z0-9_-]")
_SCHEMA_META_KEYS = ("$schema", "$id", "$comment", "examples")


def clean_text(value: Any) -> Any:
    """Strings the providers accept: no NUL bytes, no lone surrogates (they make the JSON body invalid)."""
    if not isinstance(value, str):
        return value
    if "\x00" in value:
        value = value.replace("\x00", "")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        value = value.encode("utf-8", "replace").decode("utf-8")
    return value


def clean_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages or []:
        m = dict(m)
        content = m.get("content")
        if content is None:
            content = ""
        if not isinstance(content, str):
            content = json.dumps(content, ensure_ascii=False) if not isinstance(content, list) else content
        if isinstance(content, str):
            content = clean_text(content)
            if not content.strip():
                content = "(empty)"  # Anthropic rejects empty text
        m["content"] = content
        out.append(m)
    return out


def _clean_schema(value: Any) -> Any:
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if k in _SCHEMA_META_KEYS:
                continue
            out[k] = _clean_schema(v)
        if out.get("type") == "array" and "items" not in out:
            out["items"] = {}
        return out
    if isinstance(value, list):
        return [_clean_schema(v) for v in value]
    return clean_text(value)


def clean_tools(tools: list[dict[str, Any]] | None) -> tuple[list[dict[str, Any]] | None, dict[str, str]]:
    """Valid, unique function names (letters, digits, _ and -, at most 64) and tidy schemas.

    Returns the cleaned tools and a map from the cleaned name back to the original.
    """
    if not tools:
        return tools, {}
    cleaned: list[dict[str, Any]] = []
    back: dict[str, str] = {}
    used: set[str] = set()
    for t in tools:
        if not isinstance(t, dict):
            continue
        wrapped = t.get("type") == "function" and isinstance(t.get("function"), dict)
        fn = dict(t["function"] if wrapped else t)
        original = str(fn.get("name") or "").strip()
        if not original:
            continue
        name = _TOOL_NAME_RE.sub("_", _api_tool_name(original))[:64] or "tool"
        base, n = name, 2
        while name in used:
            suffix = f"_{n}"
            name = base[: 64 - len(suffix)] + suffix
            n += 1
        used.add(name)
        back[name] = original
        back[_api_tool_name(name)] = original
        fn["name"] = name
        fn["description"] = clean_text(str(fn.get("description") or ""))
        if "parameters" in fn:
            fn["parameters"] = _clean_schema(fn["parameters"])
        cleaned.append({"type": "function", "function": fn} if wrapped else fn)
    return cleaned, back


PROVIDER_COOLDOWN_SECONDS = 60


async def complete_with_fallback(
    model_id: str,
    messages: list[dict[str, str]],
    *,
    tools: list[dict[str, Any]] | None = None,
) -> CompletionResult:
    from app.ai.registry import fallback_model_ids

    errors: list[str] = []
    own_tools = [t for t in tools or [] if not _is_server_tool(t)]
    for mid in fallback_model_ids(model_id):
        current = tools
        for attempt in range(3):
            try:
                return await complete(mid, messages, tools=current)
            except ProviderError as exc:
                text = str(exc).lower()
                if "credit balance" in text or "insufficient_quota" in text or "quota" in text or " 401" in text:
                    mark_down(mid.split(":", 1)[0], 15 * 60)  # out of credit or a bad key: use the other provider
                if exc.retryable and attempt < 2:
                    await asyncio.sleep(0.25 * (2 ** attempt))
                    continue
                if exc.retryable or " 429" in str(exc) or "network error" in str(exc):
                    # Still failing after three tries (or rate limited): try it last for a minute.
                    mark_down(mid.split(":", 1)[0], PROVIDER_COOLDOWN_SECONDS)
                if " 400" in str(exc) and current and len(own_tools) < len(current):
                    # A connected tool server sent a tool the model won't take: answer with Saker's own tools.
                    current = own_tools or None
                    continue
                errors.append(f"{mid}: {exc}")
                break
    raise ProviderError("All configured providers failed: " + "; ".join(errors or ["none configured"]))


def _is_server_tool(tool: dict[str, Any]) -> bool:
    fn = tool.get("function") if isinstance(tool.get("function"), dict) else tool
    return str(fn.get("name") or "").startswith("mcp:")


async def stream_complete(model_id: str, messages: list[dict[str, str]]) -> AsyncIterator[str]:
    """Yield true SSE token chunks from the provider when supported; else one-shot chunking.

    Falls over to the next model only before any text went out: switching models halfway would
    send the reader two different answers glued together.
    """
    from app.ai.registry import fallback_model_ids

    messages = clean_messages(messages)
    errors: list[str] = []
    for mid in fallback_model_ids(model_id):
        spec = get_model(mid)
        if not spec or not provider_configured(spec.provider):
            errors.append(f"{mid}: not configured")
            continue
        provider, name = _split_model(mid)
        sent = False
        try:
            if provider in OPENAI_STYLE:
                source = _openai_compatible_stream(mid, name, messages, provider=provider)
            elif provider == "anthropic":
                source = _anthropic_stream(mid, name, messages)
            elif provider == "google":
                source = _google_stream(mid, name, messages)
            else:
                source = None
            if source is not None:
                async for chunk in source:
                    sent = True
                    yield chunk
                return
            # Unknown provider: one-shot
            result = await complete(mid, messages)
            text = result.text
            step = max(24, len(text) // 40 or 1)
            for i in range(0, len(text), step):
                sent = True
                yield text[i : i + step]
            return
        except (ProviderError, httpx.TransportError) as exc:
            retryable = isinstance(exc, httpx.TransportError) or exc.retryable or " 429" in str(exc)
            if retryable:
                mark_down(provider, PROVIDER_COOLDOWN_SECONDS)
            detail = str(exc) if isinstance(exc, ProviderError) else f"{provider} network error: {type(exc).__name__}"
            if sent:
                logger.warning("stream broke off after text was sent model=%s: %s", mid, detail)
                raise ProviderError(f"The answer stopped partway ({detail}). Send it again to retry.", retryable=True) from exc
            errors.append(f"{mid}: {detail}")
            continue
    raise ProviderError("All configured providers failed streaming: " + "; ".join(errors or ["none configured"]))


# Providers that speak OpenAI's API, and where.
OPENAI_STYLE = {"openai": "https://api.openai.com/v1", "xai": "https://api.x.ai/v1"}


async def _openai_compatible_stream(
    model_id: str,
    name: str,
    messages: list[dict[str, str]],
    *,
    provider: str,
) -> AsyncIterator[str]:
    settings = get_settings()
    url = f"{OPENAI_STYLE[provider]}/chat/completions"
    key = provider_key(provider)
    body: dict[str, Any] = {"model": name, "messages": _openai_messages(messages), "stream": True}
    if provider == "openai" and OUTPUT_TOKENS.get():
        body["max_completion_tokens"] = OUTPUT_TOKENS.get()
    async with httpx.AsyncClient(timeout=MODEL_TIMEOUT) as client:
        async with client.stream(
            "POST",
            url,
            headers={"Authorization": f"Bearer {key}", "Accept": "text/event-stream"},
            json=body,
        ) as resp:
            if resp.status_code >= 400:
                text = (await resp.aread()).decode("utf-8", errors="replace")[:300]
                raise ProviderError(f"{provider} stream error {resp.status_code}: {text}", retryable=resp.status_code >= 500)
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if not payload or payload == "[DONE]":
                    if payload == "[DONE]":
                        break
                    continue
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                choices = data.get("choices") or []
                if not choices:
                    continue
                delta = (choices[0].get("delta") or {}).get("content")
                if delta:
                    yield delta


async def _anthropic_stream(model_id: str, name: str, messages: list[dict[str, str]]) -> AsyncIterator[str]:
    settings = get_settings()
    system = "\n".join(m["content"] for m in messages if m["role"] == "system")
    converted = _anthropic_messages(messages)
    body = {
        "model": name,
        **_anthropic_limits(),
        "system": system or "You are Saker Code, a coding assistant.",
        "messages": converted or [{"role": "user", "content": "Hello"}],
        "stream": True,
    }
    async with httpx.AsyncClient(timeout=MODEL_TIMEOUT) as client:
        async with client.stream(
            "POST",
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": provider_key("anthropic"),
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
                "accept": "text/event-stream",
            },
            json=body,
        ) as resp:
            if resp.status_code >= 400:
                text = (await resp.aread()).decode("utf-8", errors="replace")[:300]
                raise ProviderError(f"Anthropic stream error {resp.status_code}: {text}", retryable=resp.status_code >= 500)
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if not payload:
                    continue
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                if data.get("type") == "content_block_delta":
                    delta = data.get("delta") or {}
                    if delta.get("type") == "text_delta" and delta.get("text"):
                        yield delta["text"]


async def _google_stream(model_id: str, name: str, messages: list[dict[str, str]]) -> AsyncIterator[str]:
    settings = get_settings()
    contents = _google_contents(messages)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{name}:streamGenerateContent"
    async with httpx.AsyncClient(timeout=MODEL_TIMEOUT) as client:
        async with client.stream(
            "POST",
            url,
            params={"alt": "sse"},
            headers={"x-goog-api-key": provider_key("google")},
            json={"contents": contents, **({"systemInstruction": _google_system(messages)} if _google_system(messages) else {})},
        ) as resp:
            if resp.status_code >= 400:
                text = (await resp.aread()).decode("utf-8", errors="replace")[:300]
                raise ProviderError(f"Gemini stream error {resp.status_code}: {text}", retryable=resp.status_code >= 500)
            async for line in resp.aiter_lines():
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if not payload:
                    continue
                try:
                    data = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                try:
                    parts = data["candidates"][0]["content"]["parts"]
                    for p in parts:
                        if isinstance(p, dict) and p.get("text"):
                            yield p["text"]
                except (KeyError, IndexError, TypeError):
                    continue


def _responses_input(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        imgs = m.get("images") or []
        if imgs and m["role"] == "user":
            out.append({"role": "user", "content": [{"type": "input_text", "text": m["content"]}] + [
                {"type": "input_image", "image_url": f"data:{i['media_type']};base64,{i['data']}"} for i in imgs]})
        else:
            out.append({"role": m["role"], "content": m["content"]})
    return out


def _responses_tools(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    payload = _openai_tools_payload(tools)
    if not payload:
        return None
    return [{"type": "function", "name": t["function"]["name"], "description": t["function"]["description"],
             "parameters": t["function"]["parameters"], "strict": False} for t in payload]


def _parse_responses_output(output: list[Any], reverse: dict[str, str]) -> tuple[str, list[dict[str, Any]]]:
    texts: list[str] = []
    calls: list[dict[str, Any]] = []
    for item in output or []:
        if not isinstance(item, dict):
            continue
        if item.get("type") == "message":
            texts += [str(p.get("text") or "") for p in item.get("content") or []
                      if isinstance(p, dict) and p.get("type") == "output_text"]
        elif item.get("type") == "function_call":
            try:
                args = json.loads(item.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            calls.append({"name": _from_api_tool_name(str(item.get("name") or ""), reverse),
                          "args": args if isinstance(args, dict) else {}})
    return "".join(texts), calls


async def _openai_chat(
    model_id: str,
    name: str,
    messages: list[dict[str, str]],
    temperature: float,
    *,
    tools: list[dict[str, Any]] | None = None,
    provider: str = "openai",
) -> CompletionResult:
    """OpenAI (and xAI, which speaks the same API) through the Responses API: GPT-6 models refuse function tools on
    Chat Completions while they reason."""
    reverse = _build_name_map(tools)
    body: dict[str, Any] = {"model": name, "input": _responses_input(messages), "store": False}
    if OUTPUT_TOKENS.get():
        body["max_output_tokens"] = OUTPUT_TOKENS.get()
    payload_tools = _responses_tools(tools)
    if payload_tools:
        body["tools"] = payload_tools
        body["tool_choice"] = "auto"
    async with httpx.AsyncClient(timeout=MODEL_TIMEOUT) as client:
        resp = await client.post(
            f"{OPENAI_STYLE[provider]}/responses",
            headers={"Authorization": f"Bearer {provider_key(provider)}"},
            json=body,
        )
    who = "xAI" if provider == "xai" else "OpenAI"
    if resp.status_code >= 400:
        raise ProviderError(f"{who} error {resp.status_code}: {resp.text[:300]}", retryable=resp.status_code >= 500)
    data = resp.json()
    if data.get("status") == "failed":
        message = (data.get("error") or {}).get("message") or "the model call failed"
        raise ProviderError(f"{who} error: {message}", retryable=True)
    text, calls = _parse_responses_output(data.get("output") or [], reverse)
    usage = data.get("usage") or {}
    return CompletionResult(
        text=text or str(data.get("output_text") or ""),
        model_id=model_id,
        tokens_in=cached_billed_input(int(usage.get("input_tokens") or 0),
                                      int((usage.get("input_tokens_details") or {}).get("cached_tokens") or 0),
                                      CACHED_PRICE[provider]),
        tokens_out=int(usage.get("output_tokens") or 0),
        provider=provider,
        raw=data,
        tool_calls=calls,
        truncated=(data.get("incomplete_details") or {}).get("reason") == "max_output_tokens",
    )


async def _anthropic_chat(
    model_id: str,
    name: str,
    messages: list[dict[str, str]],
    temperature: float,
    *,
    tools: list[dict[str, Any]] | None = None,
) -> CompletionResult:
    reverse = _build_name_map(tools)
    system = "\n".join(m["content"] for m in messages if m["role"] == "system")
    payload_tools = _anthropic_tools_payload(tools)
    tool_names = {t["name"] for t in payload_tools or []}
    keep = keeps_thinking()

    def request(with_thinking: bool) -> dict[str, Any]:
        converted = _anthropic_messages(messages, tool_names=tool_names, model=name, thinking=with_thinking)
        body: dict[str, Any] = {
            "model": name,
            **_anthropic_limits(),
            # Cache points (like Claude Code): the system prompt, the tools and the conversation so far. Each step of an
            # agent run then re-reads the earlier steps at a tenth of the price instead of paying for them again.
            "system": [{"type": "text", "text": system or "You are Saker Code, a coding assistant.",
                        "cache_control": {"type": "ephemeral"}}],
            "messages": _cache_last(converted) or [{"role": "user", "content": "Hello"}],
        }
        if with_thinking:
            body.update(KEEP_THINKING_BODY)
        if payload_tools:
            body["tools"] = [*payload_tools[:-1], {**payload_tools[-1], "cache_control": {"type": "ephemeral"}}]
        return body

    async def send(body: dict[str, Any], with_thinking: bool) -> httpx.Response:
        headers = {
            "x-api-key": provider_key("anthropic"),
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        if with_thinking:
            headers["anthropic-beta"] = THINKING_BETA
        async with httpx.AsyncClient(timeout=MODEL_TIMEOUT) as client:
            return await client.post("https://api.anthropic.com/v1/messages", headers=headers, json=body)

    resp = await send(request(keep), keep)
    if keep and resp.status_code == 400 and _about_thinking(resp.text):
        # Claude turned down the kept thinking: send this step again at once without it, and stop trying for a while.
        _pause_keeping_thinking(resp.text)
        resp = await send(request(False), False)
    if resp.status_code >= 400:
        raise ProviderError(f"Anthropic error {resp.status_code}: {resp.text[:300]}", retryable=resp.status_code >= 500)
    data = resp.json()
    parts = data.get("content") or []
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("type") == "text")
    usage = data.get("usage") or {}
    truncated = data.get("stop_reason") == "max_tokens"
    calls = _parse_anthropic_tool_calls(parts, reverse)
    native = None
    if calls and not truncated and all(c["id"] for c in calls):
        kept = [_native_block(p) for p in parts if isinstance(p, dict) and p.get("type") in {"text", "tool_use", *THINKING_BLOCKS}]
        native = {"provider": "anthropic", "model": name, "content": [b for b in kept if b]}
    return CompletionResult(
        text=text,
        model_id=model_id,
        tokens_in=anthropic_billed_input(usage),
        tokens_out=int(usage.get("output_tokens") or 0),
        provider="anthropic",
        raw=data,
        tool_calls=calls,
        truncated=truncated,
        native=native,
    )


def _native_block(part: dict[str, Any]) -> dict[str, Any] | None:
    """One block of Claude's reply, exactly as it must go back (no citations or other response-only fields)."""
    kind = part.get("type")
    if kind == "text":
        return {"type": "text", "text": part.get("text") or ""} if part.get("text") else None
    if kind == "tool_use":
        return {"type": "tool_use", "id": part.get("id"), "name": part.get("name"), "input": part.get("input") or {}}
    if kind == "thinking":
        return {"type": "thinking", "thinking": part.get("thinking") or "", "signature": part.get("signature") or ""}
    if kind == "redacted_thinking":
        return {"type": "redacted_thinking", "data": part.get("data") or ""}
    return None


# Gemini's function declarations take an OpenAPI subset of JSON Schema: anything else ("additionalProperties",
# "$schema", "default", ...) makes the whole request fail with 400 INVALID_ARGUMENT.
_GEMINI_SCHEMA_KEYS = {
    "type", "format", "description", "nullable", "enum", "properties", "required", "items", "minItems", "maxItems",
    "minimum", "maximum", "minLength", "maxLength", "pattern", "anyOf", "title", "propertyOrdering",
}


def gemini_schema(value: Any) -> Any:
    """A JSON Schema made acceptable to Gemini's function declarations."""
    if not isinstance(value, dict):
        return value
    out: dict[str, Any] = {}
    kind = value.get("type")
    if isinstance(kind, list):  # ["string", "null"] → "string", nullable
        real = [t for t in kind if t != "null"]
        kind = real[0] if real else "string"
        if "null" in value.get("type", []):
            out["nullable"] = True
    if kind:
        out["type"] = kind
    for key, item in value.items():
        if key in {"type"} or key not in _GEMINI_SCHEMA_KEYS:
            continue
        if key == "properties" and isinstance(item, dict):
            props = {str(k): gemini_schema(v) for k, v in item.items() if isinstance(v, dict)}
            if props:
                out["properties"] = props
        elif key == "items":
            out["items"] = gemini_schema(item) if isinstance(item, dict) and item else {"type": "string"}
        elif key == "anyOf" and isinstance(item, list):
            options = [gemini_schema(v) for v in item if isinstance(v, dict) and v.get("type") != "null"]
            if len(options) == 1:
                out.update({k: v for k, v in options[0].items() if k not in out})
            elif options:
                out["anyOf"] = options
        elif key == "enum" and isinstance(item, list):
            values = [str(v) for v in item if v is not None]
            if values:
                out["enum"] = values
                out.setdefault("type", "string")
        else:
            out[key] = item
    if "oneOf" in value and "anyOf" not in out and isinstance(value["oneOf"], list):
        options = [gemini_schema(v) for v in value["oneOf"] if isinstance(v, dict)]
        if options:
            out["anyOf"] = options
    if "const" in value and "enum" not in out:
        out["enum"] = [str(value["const"])]
        out.setdefault("type", "string")
    if out.get("type") == "array" and "items" not in out:
        out["items"] = {"type": "string"}
    if "required" in out:
        names = set((out.get("properties") or {}).keys())
        required = [r for r in out["required"] if isinstance(r, str) and r in names] if isinstance(out["required"], list) else []
        if required:
            out["required"] = required
        else:
            out.pop("required")
    if not out.get("type") and "anyOf" not in out:
        out["type"] = "object" if "properties" in out else "string"
    return out


def _google_tools_payload(tools: list[dict[str, Any]] | None) -> list[dict[str, Any]] | None:
    openai_like = _openai_tools_payload(tools)
    if not openai_like:
        return None
    decls = []
    for t in openai_like:
        fn = t["function"]
        decl: dict[str, Any] = {"name": fn["name"], "description": fn.get("description") or ""}
        params = gemini_schema(fn.get("parameters") or {"type": "object"})
        # A tool with no inputs is declared without parameters (an empty object is rejected).
        if params.get("properties"):
            decl["parameters"] = params
        decls.append(decl)
    return [{"function_declarations": decls}] if decls else None


def _parse_google_tool_calls(parts: list[Any], reverse: dict[str, str]) -> list[dict[str, Any]]:
    calls: list[dict[str, Any]] = []
    for p in parts or []:
        if not isinstance(p, dict) or "functionCall" not in p:
            continue
        fc = p["functionCall"] or {}
        name = _from_api_tool_name(str(fc.get("name") or ""), reverse)
        args = fc.get("args") if isinstance(fc.get("args"), dict) else {}
        calls.append({"name": name, "args": args})
    return calls


async def _google_chat(
    model_id: str,
    name: str,
    messages: list[dict[str, str]],
    temperature: float,
    *,
    tools: list[dict[str, Any]] | None = None,
) -> CompletionResult:
    settings = get_settings()
    reverse = _build_name_map(tools)
    contents = _google_contents(messages)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{name}:generateContent"
    body: dict[str, Any] = {"contents": contents}
    if system := _google_system(messages):
        body["systemInstruction"] = system
    gtools = _google_tools_payload(tools)
    if gtools:
        body["tools"] = gtools
    async with httpx.AsyncClient(timeout=MODEL_TIMEOUT) as client:
        # The key goes in a header: a key in the URL ends up in request logs.
        resp = await client.post(url, headers={"x-goog-api-key": provider_key("google")}, json=body)
    if resp.status_code >= 400:
        raise ProviderError(f"Gemini error {resp.status_code}: {resp.text[:300]}", retryable=resp.status_code >= 500)
    data = resp.json()
    try:
        parts = data["candidates"][0]["content"]["parts"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ProviderError(f"Gemini empty response: {json.dumps(data)[:300]}") from exc
    text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and p.get("text"))
    usage = data.get("usageMetadata") or {}
    return CompletionResult(
        text=text,
        model_id=model_id,
        tokens_in=cached_billed_input(int(usage.get("promptTokenCount") or 0),
                                      int(usage.get("cachedContentTokenCount") or 0), CACHED_PRICE["google"]),
        # Gemini counts its thinking apart from the answer, and charges for both.
        tokens_out=int(usage.get("candidatesTokenCount") or 0) + int(usage.get("thoughtsTokenCount") or 0),
        provider="google",
        raw=data,
        tool_calls=_parse_google_tool_calls(parts, reverse),
        truncated=(data["candidates"][0] or {}).get("finishReason") == "MAX_TOKENS",
    )
