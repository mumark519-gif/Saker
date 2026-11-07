from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.ai_service import analyze_business_problem
from app.auth import get_current_user

router = APIRouter()


class BusinessRequest(BaseModel):
    problem: str


@router.post("/analyze")
def analyze(request: BusinessRequest, current_user: str = Depends(get_current_user)):
    analysis = analyze_business_problem(request.problem)

    return {
        "problem": request.problem,
        "analysis": analysis
    }