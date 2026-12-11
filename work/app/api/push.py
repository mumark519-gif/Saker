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
