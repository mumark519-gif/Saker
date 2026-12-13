"""Tool schemas Gemini accepts. The same function as gemini_schema in code/apps/api/app/ai/adapters.py:
keep them in step."""
from __future__ import annotations

from typing import Any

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
