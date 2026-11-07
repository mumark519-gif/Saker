from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/help", tags=["help"])

ARTICLES = [
    {
        "id": "start",
        "title": "Getting started",
        "body": (
            "Sign in, start a chat, and ask Falcon to research, write, analyze or build. "
            "Falcon Core is the onboard model and works without a third-party API key. "
            "Optional OpenAI, Anthropic, Gemini, Kimi, Ollama or local vLLM endpoints can be added in .env."
        ),
    },
    {
        "id": "models",
        "title": "Models",
        "body": (
            "The Modules menu includes Fable 5, GPT Astra, Grok, Kimi K3 and Falcon's own module. "
            "Provider-backed modules use the configured OpenAI, xAI and Kimi credentials when available; "
            "Falcon modules remain available through Falcon's own runtime."
        ),
    },
    {
        "id": "ui",
        "title": "Frontend",
        "body": (
            "The React app is the customer UI. Keep iterating there; the backend exposes "
            "/models, /help, chat streaming and the rest of /api/v1 for the screens you are building."
        ),
    },
    {
        "id": "privacy",
        "title": "Incognito and memory",
        "body": (
            "Incognito chats skip long-term memory. Normal chats can use uploaded documents and saved memories."
        ),
    },
]


@router.get("")
def help_index():
    return {"articles": ARTICLES}


@router.get("/{article_id}")
def help_article(article_id: str):
    for article in ARTICLES:
        if article["id"] == article_id:
            return article
    return {"id": article_id, "title": "Not found", "body": "That help article does not exist."}
