"""Race time estimates from recent training (Riegel extrapolation)."""

from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from runscope.core.race_predictions import RECENT_FITNESS_DAYS, compute_predictions
from runscope.db.database import get_db

router = APIRouter(prefix="/api/predictions", tags=["predictions"])


def _fmt_time_sec(sec: float) -> str:
    s = int(round(max(0.0, sec)))
    h, rem = divmod(s, 3600)
    m, s2 = divmod(rem, 60)
    if h > 0:
        return f"{h}:{m:02d}:{s2:02d}"
    return f"{m}:{s2:02d}"


class ReferenceActivityOut(BaseModel):
    id: int
    name: str
    start_date_local: Optional[str]
    distance_m: float
    moving_time_sec: int


class PredictionOut(BaseModel):
    event: str
    distance_m: float
    time_sec: float
    time_display: str
    source: str
    actual_best_time_display: Optional[str] = None


class MatchedEffortOut(BaseModel):
    event: str
    activity_id: int
    name: str
    start_date_local: str
    distance_m: float
    moving_time_sec: int


class RacePredictionsResponse(BaseModel):
    method: str
    note: str
    recent_fitness_days: int
    recent_window_start_utc: str
    recent_window_end_utc: str
    reference_from_recent_window: bool
    reference: Optional[ReferenceActivityOut]
    predictions: List[PredictionOut]
    matched_efforts: List[MatchedEffortOut]


@router.get("/race-times", response_model=RacePredictionsResponse)
def race_times(db: Session = Depends(get_db)) -> RacePredictionsResponse:
    res = compute_predictions(db)
    ref_act = res.reference
    ref_out: Optional[ReferenceActivityOut] = None
    if ref_act is not None:
        ref_out = ReferenceActivityOut(
            id=int(ref_act.id),
            name=ref_act.name or "",
            start_date_local=ref_act.start_date_local,
            distance_m=float(ref_act.distance_m or 0),
            moving_time_sec=int(ref_act.moving_time_sec or 0),
        )
    matched_by_event = {m.event: m for m in res.matched_efforts}
    pred_out = []
    for p in res.predictions:
        m = matched_by_event.get(p.event)
        pred_out.append(
            PredictionOut(
                event=p.event,
                distance_m=p.distance_m,
                time_sec=p.time_sec,
                time_display=_fmt_time_sec(p.time_sec),
                source=p.source,
                actual_best_time_display=_fmt_time_sec(m.moving_time_sec) if m else None,
            )
        )
    match_out = [
        MatchedEffortOut(
            event=m.event,
            activity_id=m.activity_id,
            name=m.name,
            start_date_local=m.start_date_local,
            distance_m=m.distance_m,
            moving_time_sec=m.moving_time_sec,
        )
        for m in res.matched_efforts
    ]
    note = (
        f"All distances use the Riegel formula (exponent 1.06) from one reference run that best matches "
        f"your current training (lowest implied 10K among runs in the last {RECENT_FITNESS_DAYS} days UTC, "
        f"preferring efforts ≥ 5 km). "
    )
    if res.used_recent_pool:
        note += "The reference run falls in that window."
    else:
        note += "No qualifying run in that window — fell back to your best historical qualifying run."
    note += " Best logged time at each standard distance (±3%) appears in the Actual best column when available."
    return RacePredictionsResponse(
        method="riegel_recent_fitness",
        note=note,
        recent_fitness_days=RECENT_FITNESS_DAYS,
        recent_window_start_utc=res.recent_window_start_utc.isoformat(),
        recent_window_end_utc=res.recent_window_end_utc.isoformat(),
        reference_from_recent_window=res.used_recent_pool,
        reference=ref_out,
        predictions=pred_out,
        matched_efforts=match_out,
    )
