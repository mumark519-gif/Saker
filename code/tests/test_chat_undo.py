def test_try_again_removes_the_last_exchange(auth_client):
    from app.db import SessionLocal
    from app.models import Conversation, Message, User

    with SessionLocal() as db:
        user = db.query(User).order_by(User.created_at.desc()).first()
        c = Conversation(user_id=user.id, title="Colors", model_id="m")
        db.add(c)
        db.flush()
        db.add(Message(conversation_id=c.id, role="user", content="Name a color"))
        db.commit()
        db.add(Message(conversation_id=c.id, role="assistant", content="Blue"))
        db.commit()
        cid = c.id
    r = auth_client.post(f"/api/ai/conversations/{cid}/undo-last", json={})
    assert r.status_code == 200 and r.json() == {"text": "Name a color"}
    assert auth_client.get(f"/api/ai/conversations/{cid}").json()["messages"] == []
    assert auth_client.post(f"/api/ai/conversations/{cid}/undo-last", json={}).status_code == 409
    renamed = auth_client.patch(f"/api/ai/conversations/{cid}", json={"title": "Favourite colors"})
    assert renamed.json()["title"] == "Favourite colors"
