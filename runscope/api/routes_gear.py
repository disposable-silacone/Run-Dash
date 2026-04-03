"""Shoe / gear tracking — Section 8.1 Phase 2."""

from __future__ import annotations

from typing import List, Optional

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from runscope.core.strava_gear_sync import sync_shoes_from_strava
from runscope.db.database import get_db
from runscope.db.models import Gear

router = APIRouter(prefix="/api/gear", tags=["gear"])

MILE_M = 1609.344


class GearOut(BaseModel):
    id: str
    name: str
    brand: Optional[str]
    model: Optional[str]
    total_distance_m: float
    retired: int
    retirement_distance_m: float
    notes: Optional[str]
    distance_miles: float
    toward_retirement_pct: float

    class Config:
        from_attributes = True


def _gear_to_out(g: Gear) -> GearOut:
    miles = g.total_distance_m / MILE_M
    cap = g.retirement_distance_m or 1
    pct = min(100.0, max(0.0, (g.total_distance_m / cap) * 100.0))
    return GearOut(
        id=g.id,
        name=g.name,
        brand=g.brand,
        model=g.model,
        total_distance_m=g.total_distance_m,
        retired=g.retired,
        retirement_distance_m=g.retirement_distance_m,
        notes=g.notes,
        distance_miles=round(miles, 1),
        toward_retirement_pct=round(pct, 1),
    )


@router.get("", response_model=List[GearOut])
def list_gear(db: Session = Depends(get_db)) -> List[GearOut]:
    rows = db.execute(select(Gear).order_by(Gear.retired.asc(), Gear.name.asc())).scalars().all()
    return [_gear_to_out(g) for g in rows]


class SyncShoesResponse(BaseModel):
    updated: int


@router.post("/sync-strava", response_model=SyncShoesResponse)
def post_sync_shoes_strava(db: Session = Depends(get_db)) -> SyncShoesResponse:
    try:
        n = sync_shoes_from_strava(db)
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except httpx.HTTPStatusError as e:
        raise HTTPException(
            status_code=502,
            detail=f"Strava shoes request failed: {e.response.status_code}",
        ) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return SyncShoesResponse(updated=n)
