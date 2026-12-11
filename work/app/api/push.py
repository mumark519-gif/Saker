"""Push notifications to the person's phones and computers."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import get_db
from app.services import push_service

router = APIRouter(prefix="/notifications/push", tags=["notifications"])


class Keys(BaseModel):
    p256dh: str = Field(min_length=10, max_length=200)
    auth: str = Field(min_length=8, max_length=100)


class SubscribeBody(BaseModel):
    model_config = ConfigDict(extra="ignore")
    endpoint: str = Field(min_length=10, max_length=2000)
    keys: Keys
    device: str = Field(default="", max_length=120)


class EndpointBody(BaseModel):
    endpoint: str = Field(min_length=10, max_length=2000)


@router.get("")
def status(username: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"public_key": push_service.public_key(), "devices": push_service.devices(db, username)}


@router.post("")
def subscribe(body: SubscribeBody, username: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return push_service.subscribe(db, username, body.endpoint, body.keys.p256dh, body.keys.auth, body.device)


@router.post("/remove")
def unsubscribe(body: EndpointBody, username: str = Depends(get_current_user), db: Session = Depends(get_db)):
    push_service.unsubscribe(db, username, body.endpoint)
    return {"ok": True}


@router.post("/test")
def test(username: str = Depends(get_current_user), db: Session = Depends(get_db)):
    return push_service.test(db, username)


# ---------------------------------------------------------------- texts and WhatsApp

phone_router = APIRouter(prefix="/notifications/phone", tags=["notifications"])


class PhoneBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phone: str = Field(min_length=6, max_length=24)
    channel: str = Field(pattern="^(whatsapp|sms)$")
    level: str = Field(default="important", pattern="^(important|everything)$")


class CodeBody(BaseModel):
    code: str = Field(min_length=4, max_length=12)


class LevelBody(BaseModel):
    level: str = Field(pattern="^(important|everything)$")


@phone_router.get("")
def phone_status(username: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import phone_messages

    return phone_messages.status(db, username)


@phone_router.post("")
def phone_start(body: PhoneBody, username: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import phone_messages

    return phone_messages.start(db, username, body.phone, body.channel, body.level)


@phone_router.post("/verify")
def phone_verify(body: CodeBody, username: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import phone_messages

    return phone_messages.verify(db, username, body.code)


@phone_router.patch("")
def phone_level(body: LevelBody, username: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from app.services import phone_messages

    return phone_messages.update(db, username, body.level)


@phone_router.delete("", status_code=204)
def phone_remove(username: str = Depends(get_current_user), db: Session = Depends(get_db)):
    from fastapi import Response

    from app.services import phone_messages

    phone_messages.remove(db, username)
    return Response(status_code=204)
