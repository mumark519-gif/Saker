"""Gemini rejects JSON Schema keys outside its OpenAPI subset (a live 400 on "additionalProperties")."""
import json

from app.ai.adapters import _google_tools_payload, gemini_schema


def test_gemini_schema_drops_unsupported_keys_and_fixes_types():
    schema = {
        "$schema": "http://json-schema.org/draft-07/schema#",
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "path": {"type": "string", "default": "."},
            "limit": {"type": ["integer", "null"]},
            "tags": {"type": "array"},
            "mode": {"const": "fast"},
            "opts": {"type": "object", "additionalProperties": {"type": "string"}, "properties": {}},
            "pick": {"anyOf": [{"type": "string"}, {"type": "null"}]},
        },
        "required": ["path", "missing"],
    }
    out = gemini_schema(schema)
    text = json.dumps(out)
    for bad in ("additionalProperties", "$schema", "default", "const"):
        assert bad not in text
    assert out["required"] == ["path"]
    assert out["properties"]["limit"] == {"nullable": True, "type": "integer"}
    assert out["properties"]["tags"]["items"] == {"type": "string"}
    assert out["properties"]["mode"] == {"enum": ["fast"], "type": "string"}
    assert out["properties"]["pick"]["type"] == "string"


def test_tools_without_inputs_have_no_parameters():
    tools = [
        {"type": "function", "function": {"name": "list_files", "description": "List", "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
        {"type": "function", "function": {"name": "read_file", "description": "Read", "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"], "additionalProperties": False}}},
    ]
    decls = _google_tools_payload(tools)[0]["function_declarations"]
    assert "parameters" not in decls[0]
    assert decls[1]["parameters"] == {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}


def test_real_agent_tools_are_accepted_shapes():
    from app.agent.tools import tool_specs

    decls = _google_tools_payload(tool_specs())[0]["function_declarations"]
    assert decls and "additionalProperties" not in json.dumps(decls) and "$schema" not in json.dumps(decls)
