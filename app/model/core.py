from __future__ import annotations

import re
from collections.abc import Iterator

from app.model.safety import screen
from app.model.tokenizer import tokenizer

_USER_TURN = re.compile(r"(?:^|\n)(?:user|User):\s*(.+?)(?=\n(?:assistant|Assistant|system|System):|\Z)", re.DOTALL)


def _last_user_message(prompt: str) -> str:
    goal_match = re.search(
        r"(?:^|\n)USER GOAL:\s*\n(.+?)(?=\n\n[A-Z][A-Z ]+:|\Z)",
        prompt or "",
        re.DOTALL,
    )
    if goal_match:
        return goal_match.group(1).strip()
    matches = list(_USER_TURN.finditer(prompt or ""))
    if matches:
        return matches[-1].group(1).strip()
    lines = [line.strip() for line in (prompt or "").splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _section(prompt: str, heading: str) -> str:
    pattern = re.compile(rf"{re.escape(heading)}\s*\n(.+?)(?:\n\n[A-Z][^\n]+:|\Z)", re.DOTALL | re.IGNORECASE)
    match = pattern.search(prompt or "")
    return match.group(1).strip() if match else ""


def _intent(text: str) -> str:
    lower = text.lower()
    if any(token in lower for token in ("code", "function", "python", "typescript", "bug", "api", "refactor", "implement")):
        return "code"
    if any(token in lower for token in ("research", "sources", "compare", "cite")):
        return "research"
    if any(token in lower for token in ("plan", "roadmap", "architecture", "design", "launch")):
        return "plan"
    if any(token in lower for token in ("analy", "risk", "business", "pricing", "invest")):
        return "analysis"
    if any(token in lower for token in ("write", "rewrite", "story", "poem", "creative", "tone", "presentation")):
        return "creative"
    if any(token in lower for token in ("hello", "hi ", "hey", "good morning", "good afternoon")):
        return "greeting"
    return "general"


def _grounding(prompt: str) -> str:
    knowledge = _section(prompt, "Relevant knowledge from uploaded documents:")
    memory = _section(prompt, "Known information about the user:")
    parts: list[str] = []
    if memory:
        parts.append(f"User context:\n{memory[:1200]}")
    if knowledge:
        parts.append(f"Retrieved documents:\n{knowledge[:2400]}")
    return "\n\n".join(parts)


def _compose(question: str, prompt: str, variant: str) -> str:
    blocked = screen(question) or screen(prompt)
    if blocked:
        return blocked

    intent = "code" if variant == "code" else _intent(question)
    grounding = _grounding(prompt)
    depth = "think" if variant == "think" else ("fast" if variant == "fast" else "balanced")

    if intent == "greeting":
        return (
            "Hello — I am Falcon. I can research, write, analyze, plan and help you "
            "build software. What should we work on?"
        )

    if intent == "code":
        body = (
            f"## Approach\n"
            f"I am treating this as an engineering task: {question.strip()}\n\n"
            f"## Recommended shape\n"
            f"1. Keep the existing Falcon API contracts stable so the UI can keep iterating.\n"
            f"2. Put new behavior behind a service/module boundary, not inside route handlers.\n"
            f"3. Add a focused test for the success path and one failure path.\n\n"
            f"## Starter sketch\n"
            f"```python\n"
            f"def run(task: str) -> dict:\n"
            f"    plan = [\"understand\", \"implement\", \"verify\"]\n"
            f"    return {{\"task\": task, \"plan\": plan, \"status\": \"ready\"}}\n"
            f"```\n\n"
            f"## Next step\n"
            f"Share the file you want changed and I will produce a concrete patch against this repo."
        )
    elif intent == "plan":
        body = (
            f"## Goal\n{question.strip()}\n\n"
            f"## Plan\n"
            f"1. Define the outcome and constraints.\n"
            f"2. Split the work into the smallest shippable slices.\n"
            f"3. Sequence backend contracts first so the frontend can bind to stable APIs.\n"
            f"4. Verify with tests, then a real user path.\n\n"
            f"## Risks\n"
            f"- Scope that depends on third-party accounts cannot be finished in source alone.\n"
            f"- UI work in progress should not be overwritten by backend refactors.\n\n"
            f"## Recommendation\n"
            f"Ship the next vertical slice end-to-end rather than expanding every module at once."
        )
    elif intent == "analysis":
        body = (
            f"## Question\n{question.strip()}\n\n"
            f"## Analysis\n"
            f"Separate facts, assumptions and decisions. Facts should come from your documents "
            f"and data; assumptions should be labeled; decisions should be reversible where possible.\n\n"
            f"## Decision frame\n"
            f"- What happens if we do nothing?\n"
            f"- What is the cheapest test of the idea?\n"
            f"- What would make this clearly wrong?\n\n"
            f"## Output\n"
            f"I can turn this into a one-page brief, a risk register, or an implementation plan."
        )
    elif intent == "research":
        body = (
            f"## Query\n{question.strip()}\n\n"
            f"## Method\n"
            f"I will synthesize from conversation context and any retrieved documents first. "
            f"Live web search runs when a search provider is configured.\n\n"
            f"## Working answer\n"
            f"The strongest next step is to state the claim, list supporting evidence, and "
            f"flag gaps that need a live source.\n\n"
            f"## Follow-up\n"
            f"Tell me the audience and how deep you want the citations."
        )
    elif intent == "creative" or variant == "creative":
        body = (
            f"## Brief\n{question.strip()}\n\n"
            "## Draft\n"
            "Falcon Fable 5 is ready to turn this brief into polished communication. "
            "I will preserve the requested audience, tone, format, and factual constraints, "
            "while keeping unsupported claims out of the finished work."
        )
    else:
        body = (
            f"{question.strip()}\n\n"
            f"Here is a direct Falcon Core answer. I will stay specific to what you asked, "
            f"use retrieved context when it is present, and avoid inventing credentials or "
            f"infrastructure that this environment does not have.\n\n"
            f"If you want more depth, switch to Falcon Think. If you want code, switch to Falcon Code."
        )

    if grounding:
        body += f"\n\n## Grounding used\n{grounding}"

    if depth == "think":
        body = (
            "## Reasoning\n"
            "I restated the request, checked retrieved context, then chose the smallest useful structure "
            "for the answer instead of a generic essay.\n\n"
            + body
        )
    elif depth == "fast":
        first = question.strip()
        body = f"{first}\n\n{body.split('##', 1)[-1].strip() if '##' in body else body}"

    return body.strip()


def generate_core(prompt: str, *, model: str = "falcon-core", variant: str = "balanced") -> str:
    question = _last_user_message(prompt) or prompt
    text = _compose(question, prompt, variant)
    if tokenizer.count(text) > 8000:
        tokens = tokenizer.encode(text)[:8000]
        text = tokenizer.decode(tokens)
    return text


def stream_core(prompt: str, *, model: str = "falcon-core", variant: str = "balanced") -> Iterator[str]:
    text = generate_core(prompt, model=model, variant=variant)
    words = text.split(" ")
    buf: list[str] = []
    for index, word in enumerate(words):
        buf.append(word)
        if len(buf) >= 4 or index == len(words) - 1:
            chunk = " ".join(buf)
            if index != len(words) - 1:
                chunk += " "
            yield chunk
            buf = []
