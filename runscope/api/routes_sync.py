"""Manual Strava sync — Section 4.3."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from stravalib.exc import RateLimitExceeded

from runscope.core.strava_sync import sync_new_strava_activities
from runscope.db.database import get_db

router = APIRouter(prefix="/api/sync", tags=["sync"])


class StravaSyncResponse(BaseModel):
    imported: int
    skipped_existing: int
    skipped_type: int
    failed: int
    errors: list[dict]


@router.post("/strava", response_model=StravaSyncResponse)
def post_sync_strava(db: Session = Depends(get_db)) -> StravaSyncResponse:
    try:
        r = sync_new_strava_activities(db)
    except FileNotFoundError as e:
        raise HTTPException(status_code=503, detail=str(e)) from e
    except RateLimitExceeded as e:
        raise HTTPException(
            status_code=429,
            detail="Strava rate limit reached. Wait about 15 minutes and try again.",
        ) from e
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return StravaSyncResponse(**r.to_dict())
