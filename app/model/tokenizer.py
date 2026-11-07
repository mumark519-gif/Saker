from __future__ import annotations

import re

_TOKEN = re.compile(r"\w+|[^\w\s]", re.UNICODE)


class FalconTokenizer:
    """Whitespace/punctuation tokenizer used by Falcon Core and cache keys."""

    def encode(self, text: str) -> list[str]:
        return _TOKEN.findall(text or "")

    def decode(self, tokens: list[str]) -> str:
        out: list[str] = []
        for token in tokens:
            if out and token.isalnum() and out[-1][-1:].isalnum():
                out.append(" ")
            out.append(token)
        return "".join(out)

    def count(self, text: str) -> int:
        return len(self.encode(text))


tokenizer = FalconTokenizer()
