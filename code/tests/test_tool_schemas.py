"""Every tool sent to a model provider must have a valid JSON Schema (draft 2020-12).

Anthropic rejects the whole request otherwise ("tools.N.custom.input_schema: JSON schema is invalid").
"""

from jsonschema import Draft202012Validator

from app.agent.tools import tool_specs
from app.ai.adapters import _anthropic_tools_payload, _google_tools_payload, _openai_tools_payload, normalize_tool_schema
from app.services import shared_memory


def _check(schema: dict) -> None:
    Draft202012Validator.check_schema(schema)
    assert schema["type"] == "object"
    for name, prop in schema.get("properties", {}).items():
        assert isinstance(prop, dict), f"property {name} is not a schema: {prop!r}"
    assert isinstance(schema.get("required", []), list)


def _all_specs() -> list[dict]:
    specs = list(tool_specs())
    specs += shared_memory.tool_specs("dev@example.com") or []
    return specs


def test_builtin_tool_schemas_are_valid():
    for spec in tool_specs():
        _check(spec["parameters"])


def test_anthropic_payload_schemas_are_valid():
    payload = _anthropic_tools_payload(_all_specs())
    assert payload
    for tool in payload:
        _check(tool["input_schema"])


def test_openai_and_google_payload_schemas_are_valid():
    for tool in _openai_tools_payload(_all_specs()):
        _check(tool["function"]["parameters"])
    gtools = _google_tools_payload(_all_specs())
    assert gtools


def test_normalize_repairs_bad_schemas():
    # shorthand
    _check(normalize_tool_schema({"path": "string", "count": "int", "flags": "list"}))
    # draft-04 style required flags, nullable, bad type names, array without items fixed recursively
    bad = {
        "type": "object",
        "properties": {
            "a": {"type": "str", "required": True},
            "b": {"type": "string", "nullable": True},
            "c": {"type": "object", "properties": {"d": "boolean"}},
            "e": {"type": "array", "items": {"type": "object", "properties": {"f": "string"}}},
        },
        "required": ["a", "missing"],
    }
    fixed = normalize_tool_schema(bad)
    _check(fixed)
    assert fixed["required"] == ["a"]
    assert fixed["properties"]["b"]["type"] == ["string", "null"]
    # empty / garbage
    _check(normalize_tool_schema(None))
    _check(normalize_tool_schema({}))
    _check(normalize_tool_schema("nope"))
