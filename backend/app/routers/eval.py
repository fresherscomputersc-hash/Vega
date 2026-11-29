"""Reliability and regression harness endpoint (PS-1 §9).

Read-only: it runs the versioned corpus in-process and returns the report. Available to
any authenticated user so an evaluator can inspect model consistency without admin
rights.
"""
from fastapi import APIRouter, Depends

from ..deps import get_current_user
from ..models import User
from ..services.eval import reliability_report

router = APIRouter(prefix="/api/v1/eval", tags=["eval"])


@router.get("/reliability")
def reliability(current: User = Depends(get_current_user)):
    """Run the versioned regression corpus and prioritisation consistency checks."""
    return reliability_report()
