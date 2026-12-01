from app.models import Conversation


def save_message(
    db,
    username: str,
    chat_id: int,
    role: str,
    message: str,
    sources: list[dict] | None = None,
):

    db.add(
        Conversation(
            username=username,
            chat_id=chat_id,
            role=role,
            message=message,
            sources=sources or None,
        )
    )

    db.commit()
