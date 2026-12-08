from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app import auth
from app.core.settings import settings
from app.database import get_db
from app.schemas import User
from app.services import auth_service
from app.services.password_policy import PasswordPolicyError
from app.services.rate_limit import client_identity

router = APIRouter()


@router.post("/register")
def register(
    user: User,
    db: Session = Depends(get_db),
):
    try:
        return auth_service.register(user, db)
    except PasswordPolicyError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/login")
def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    return auth_service.login(
        form_data,
        db,
        user_agent=request.headers.get("user-agent"),
        ip_address=client_identity(request, settings.trusted_proxy_hops),
    )


@router.post("/session/renew")
def renew_session(
    request: Request,
    current_user: str = Depends(auth.get_current_user),
    token: str = Depends(auth.oauth2_scheme),
    db: Session = Depends(get_db),
):
    renewed = auth_service.renew_session(
        db,
        token,
        user_agent=request.headers.get("user-agent"),
        ip_address=client_identity(request, settings.trusted_proxy_hops),
    )
    if not renewed:
        raise HTTPException(401, "Your sign-in has ended. Sign in again.")
    return renewed


@router.get("/profile")
def profile(
    current_user: str = Depends(auth.get_current_user),
):
    return {"message": f"Welcome {current_user}!"}
