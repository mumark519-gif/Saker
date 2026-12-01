from app.agents.classifier import CLASSIFIER_PROMPT
from app.agents.research_agent import RESEARCH_PROMPT
from app.services.ai.ai_gateway import generate


def get_system_prompt(message: str):
    """Falcon Work uses one general specialist prompt for every legacy route."""
    return RESEARCH_PROMPT


def classify_agent(message: str):
    """Classify a request using Falcon's unified AI provider gateway."""
    prompt = (
        CLASSIFIER_PROMPT
        + "\n\nQuestion:\n"
        + str(message).strip()
    )
    response = generate(prompt)
    return response.strip().upper()


def route_agent(message: str):
    return get_system_prompt(message)
