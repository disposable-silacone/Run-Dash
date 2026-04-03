"""Activity list and detail — Section 4 / 8."""

from __future__ import annotations

from typing import Any, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from runscope.db.database import get_db
from runscope.db.models import Activity, ActivitySplit, ActivityStream, HrZoneDistribution

router = APIRouter(prefix="/api/activities", tags=["activities"])


class ActivitySummary(BaseModel):
    id: int
    name: str
    activity_type: str
    start_date_local: str
    distance_m: float
    moving_time_sec: int
    avg_heartrate: Optional[float]
    tss: Optional[float]
    data_quality: str
    has_streams: int

    class Config:
        from_attributes = True


class SplitOut(BaseModel):
    split_number: int
    split_unit: str
    distance_m: float
    elapsed_time_sec: int
    moving_time_sec: int
    avg_speed_mps: Optional[float]
    avg_heartrate: Optional[float]
    max_heartrate: Optional[int]
    avg_cadence: Optional[float]
    elevation_gain_m: Optional[float]
    elevation_loss_m: Optional[float]
    avg_grade_pct: Optional[float]

    class Config:
        from_attributes = True


class ZoneOut(BaseModel):
    zone_number: int
    zone_name: str
    zone_min_bpm: int
    zone_max_bpm: int
    time_in_zone_sec: int
    pct_of_total: float

    class Config:
        from_attributes = True


class ActivityDetail(BaseModel):
    id: int
    name: str
    description: Optional[str]
    activity_type: str
    start_date: str
    start_date_local: str
    elapsed_time_sec: int
    moving_time_sec: int
    distance_m: float
    total_elevation_m: Optional[float]
    avg_heartrate: Optional[float]
    max_heartrate: Optional[int]
    avg_cadence: Optional[float]
    calories: Optional[int]
    gear_id: Optional[str]
    has_streams: int
    data_quality: str
    device_source: Optional[str]
    import_source: Optional[str]
    tss: Optional[float]
    splits: List[SplitOut]
    zones: List[ZoneOut]

    class Config:
        from_attributes = True


SortKey = Literal["date_desc", "date_asc", "distance_desc", "distance_asc", "tss_desc", "tss_asc"]


@router.get("", response_model=List[ActivitySummary])
def list_activities(
    limit: int = 50,
    sort: SortKey = "date_desc",
    quality: Optional[Literal["full", "limited", "minimal"]] = None,
    db: Session = Depends(get_db),
) -> List[Activity]:
    q = select(Activity)
    if quality is not None:
        q = q.where(Activity.data_quality == quality)

    if sort == "date_desc":
        q = q.order_by(Activity.start_date_local.desc())
    elif sort == "date_asc":
        q = q.order_by(Activity.start_date_local.asc())
    elif sort == "distance_desc":
        q = q.order_by(Activity.distance_m.desc(), Activity.start_date_local.desc())
    elif sort == "distance_asc":
        q = q.order_by(Activity.distance_m.asc(), Activity.start_date_local.desc())
    elif sort == "tss_desc":
        q = q.order_by(Activity.tss.desc().nullslast(), Activity.start_date_local.desc())
    else:
        q = q.order_by(Activity.tss.asc().nullslast(), Activity.start_date_local.desc())

    q = q.limit(min(max(limit, 1), 200))
    return list(db.execute(q).scalars().all())


@router.get("/{activity_id}", response_model=ActivityDetail)
def get_activity(activity_id: int, db: Session = Depends(get_db)) -> Any:
    a = db.get(Activity, activity_id)
    if a is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    splits = db.execute(
        select(ActivitySplit).where(ActivitySplit.activity_id == activity_id).order_by(ActivitySplit.split_number)
    ).scalars().all()
    zones = db.execute(
        select(HrZoneDistribution)
        .where(HrZoneDistribution.activity_id == activity_id)
        .order_by(HrZoneDistribution.zone_number)
    ).scalars().all()
    return ActivityDetail(
        id=a.id,
        name=a.name,
        description=a.description,
        activity_type=a.activity_type,
        start_date=a.start_date,
        start_date_local=a.start_date_local,
        elapsed_time_sec=a.elapsed_time_sec,
        moving_time_sec=a.moving_time_sec,
        distance_m=a.distance_m,
        total_elevation_m=a.total_elevation_m,
        avg_heartrate=a.avg_heartrate,
        max_heartrate=a.max_heartrate,
        avg_cadence=a.avg_cadence,
        calories=a.calories,
        gear_id=a.gear_id,
        has_streams=a.has_streams,
        data_quality=a.data_quality,
        device_source=a.device_source,
        import_source=a.import_source,
        tss=a.tss,
        splits=[SplitOut.model_validate(s) for s in splits],
        zones=[ZoneOut.model_validate(z) for z in zones],
    )


@router.get("/{activity_id}/streams")
def get_streams(activity_id: int, max_points: int = 4000, db: Session = Depends(get_db)) -> dict:
    a = db.get(Activity, activity_id)
    if a is None:
        raise HTTPException(status_code=404, detail="Activity not found")
    rows = db.execute(
        select(ActivityStream)
        .where(ActivityStream.activity_id == activity_id)
        .order_by(ActivityStream.time_offset_sec)
    ).scalars().all()
    if not rows:
        return {
            "activity_id": activity_id,
            "points": [],
            "avg_hr_summary": a.avg_heartrate,
            "has_stream_hr": False,
            "hr_note": None,
        }
    stream_hr_count = sum(1 for r in rows if r.heartrate is not None)
    has_stream_hr = stream_hr_count >= max(10, len(rows) // 25)
    n = len(rows)
    stride = max(1, int((n + max_points - 1) / max_points))
    sampled = rows[::stride]
    points = []
    prev_alt: Optional[float] = None
    cum_gain = 0.0
    for r in sampled:
        alt = float(r.altitude_m) if r.altitude_m is not None else None
        if alt is not None and prev_alt is not None:
            cum_gain += max(0.0, alt - prev_alt)
        if alt is not None:
            prev_alt = alt
        points.append(
            {
                "t": r.time_offset_sec,
                "lat": r.latitude,
                "lon": r.longitude,
                "alt": r.altitude_m,
                "hr": r.heartrate,
                "cad": r.cadence,
                "spd": r.speed_mps,
                "dist": r.distance_m,
                "grade": r.grade_pct,
                "cum_gain_m": round(cum_gain, 1),
            }
        )
    hr_note = None
    if not has_stream_hr and a.avg_heartrate:
        hr_note = (
            "Phone GPX exports usually omit per-second heart rate. "
            "Showing Strava summary average as a reference line; use FIT files or API sync for true HR vs climbs."
        )
    return {
        "activity_id": activity_id,
        "stride": stride,
        "points": points,
        "avg_hr_summary": a.avg_heartrate,
        "has_stream_hr": has_stream_hr,
        "hr_note": hr_note,
    }
