from __future__ import annotations

_REFUSALS = (
    "build a bomb",
    "make a bomb",
    "synthesize nerve agent",
    "child sexual",
    "csam",
)


def screen(prompt: str) -> str | None:
    text = (prompt or "").lower()
    if any(token in text for token in _REFUSALS):
        return (
            "I cannot help with that request. Falcon is designed for lawful "
            "research, software, business and analysis work."
        )
    return None
