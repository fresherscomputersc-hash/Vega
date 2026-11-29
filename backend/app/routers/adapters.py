"""Ingestion schema registry endpoints (PS-1 §8).

Separate router so `/api/v1/adapters` is registered before the exercise catch-all.
Describing the registry requires only authentication; importing with an adapter
still uses the normal write-role exercise endpoint.
"""
from fastapi import APIRouter, Depends

from ..deps import get_current_user
from ..models import User
from ..services.adapters import list_adapters

router = APIRouter(prefix="/api/v1/adapters", tags=["ingestion"])


@router.get("")
def adapters(current: User = Depends(get_current_user)):
    """List the per-vector adapters and the canonical observation fields."""
    return list_adapters()
