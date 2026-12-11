"""Code review: several reviewers read a pull request at once; Saker posts what's real on GitHub."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import get_current_user
from app.models import CodeReview, User
from app.services import code_review

router = APIRouter(prefix="/api/reviews", tags=["reviews"])


class ReviewCreate(BaseModel):
    url: str = Field(min_length=10, max_length=500)
    depth: str = Field(default="standard", pattern="^(quick|standard|deep)$")
    post: bool = False
    model_id: str | None = Field(default=None, max_length=120)


@router.get("")
def list_reviews(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    rows = (db.query(CodeReview).filter(CodeReview.user_id == user.id).order_by(CodeReview.created_at.desc()).limit(50).all())
    return {"reviews": [code_review.out(r) for r in rows]}


@router.post("")
def start_review(body: ReviewCreate, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    return code_review.out(code_review.start(db, user, body.url, body.depth, body.post, body.model_id))


@router.get("/{review_id}")
def get_review(review_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> dict:
    row = db.get(CodeReview, review_id)
    if row is None or row.user_id != user.id:
        raise HTTPException(404, "Review not found.")
    return code_review.out(row)
