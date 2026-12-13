import json

from app.services.gemini_schema import gemini_schema


def test_gemini_schema_drops_keys_gemini_rejects():
    out = gemini_schema({"type": "object", "additionalProperties": False, "$schema": "x",
                         "properties": {"q": {"type": ["string", "null"], "default": ""}, "n": {"type": "array"}},
                         "required": ["q", "gone"]})
    text = json.dumps(out)
    assert "additionalProperties" not in text and "$schema" not in text and "default" not in text
    assert out["required"] == ["q"] and out["properties"]["q"] == {"nullable": True, "type": "string"}
    assert out["properties"]["n"]["items"] == {"type": "string"}
