"""Dashboard summary endpoints."""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from runscope.core.chart_ranges import DEFAULT_CHART_RANGE, MileageBucket, resolve_chart_range
from runscope.db.database import get_db
from runscope.db.models import Activity, DailyTrainingLoad, HrZoneDistribution

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])

MILE_M = 1609.344


def _parse_activity_utc_date(a: Activity) -> Optional[date]:
    try:
        raw = str(a.start_date).replace("Z", "+00:00")
        if "+" not in raw and raw.count("-") >= 3:
            raw = raw + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC).date()
    except ValueError:
        return None


def _parse_activity_local_date(a: Activity) -> Optional[date]:
    s = a.start_date_local or a.start_date or ""
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def _ytd_run_stats_utc(db: Session) -> RunStatsBlock:
    today_u = datetime.now(UTC).date()
    y0 = date(today_u.year, 1, 1)
    cutoff = datetime.combine(y0 - timedelta(days=1), datetime.min.time().replace(tzinfo=UTC)).isoformat()
    acts = list(db.execute(select(Activity).where(Activity.start_date >= cutoff)).scalars().all())
    in_y = [
        a
        for a in acts
        if (d := _parse_activity_utc_date(a)) is not None and y0 <= d <= today_u
    ]
    return _aggregate_run_stats(in_y)


def _oldest_training_load_date(db: Session) -> Optional[date]:
    r = db.execute(select(DailyTrainingLoad.date).order_by(DailyTrainingLoad.date.asc()).limit(1)).scalar_one_or_none()
    if not r:
        return None
    return date.fromisoformat(str(r))


def _earliest_activity_utc_date(db: Session) -> Optional[date]:
    a = db.execute(select(Activity).order_by(Activity.start_date.asc()).limit(1)).scalar_one_or_none()
    if a is None:
        return None
    return _parse_activity_utc_date(a)


def _resolve_chart_range_db(db: Session, preset: str):
    today = datetime.now(UTC).date()
    return resolve_chart_range(
        preset,
        today,
        _earliest_activity_utc_date(db),
        _oldest_training_load_date(db),
    )


def _aggregate_run_stats(activities: List[Activity]) -> "RunStatsBlock":
    n = len(activities)
    dist = sum(float(a.distance_m or 0) for a in activities)
    mov = sum(int(a.moving_time_sec or 0) for a in activities)
    pace = None
    if dist > 0 and mov > 0:
        mps = dist / mov
        if mps > 0.2:
            pace = (MILE_M / mps) / 60.0
    return RunStatsBlock(
        activity_count=n,
        distance_m=round(dist, 1),
        distance_miles=round(dist / MILE_M, 2),
        moving_time_sec=mov,
        avg_pace_min_per_mi=round(pace, 2) if pace is not None else None,
    )


class RunStatsBlock(BaseModel):
    activity_count: int
    distance_m: float
    distance_miles: float
    moving_time_sec: int
    avg_pace_min_per_mi: Optional[float]


class DashboardSummary(BaseModel):
    activity_count: int
    latest_ctl: Optional[float]
    latest_atl: Optional[float]
    latest_tsb: Optional[float]
    latest_ctl_date: Optional[str]
    daily_tss_on_model_date: Optional[float]
    runs_on_model_date: int
    stats_on_model_date: RunStatsBlock
    stats_7_days_ending_model_date: RunStatsBlock
    stats_ytd_utc: RunStatsBlock


@router.get("/summary", response_model=DashboardSummary)
def summary(db: Session = Depends(get_db)) -> DashboardSummary:
    cnt = db.execute(select(func.count()).select_from(Activity)).scalar_one()
    stats_ytd = _ytd_run_stats_utc(db)
    last = db.execute(select(DailyTrainingLoad).order_by(DailyTrainingLoad.date.desc()).limit(1)).scalar_one_or_none()
    empty_stats = RunStatsBlock(
        activity_count=0,
        distance_m=0.0,
        distance_miles=0.0,
        moving_time_sec=0,
        avg_pace_min_per_mi=None,
    )
    if last is None:
        return DashboardSummary(
            activity_count=int(cnt or 0),
            latest_ctl=None,
            latest_atl=None,
            latest_tsb=None,
            latest_ctl_date=None,
            daily_tss_on_model_date=None,
            runs_on_model_date=0,
            stats_on_model_date=empty_stats,
            stats_7_days_ending_model_date=empty_stats,
            stats_ytd_utc=stats_ytd,
        )

    model_d = date.fromisoformat(last.date)
    day_start = f"{last.date}T"
    day_end = f"{(model_d + timedelta(days=1)).isoformat()}T"
    acts_model_day = list(
        db.execute(
            select(Activity).where(
                Activity.start_date_local >= day_start,
                Activity.start_date_local < day_end,
            )
        )
        .scalars()
        .all()
    )
    win_start = model_d - timedelta(days=6)
    all_acts = list(db.execute(select(Activity)).scalars().all())
    acts_7d: List[Activity] = []
    for a in all_acts:
        ld = _parse_activity_local_date(a)
        if ld is not None and win_start <= ld <= model_d:
            acts_7d.append(a)

    return DashboardSummary(
        activity_count=int(cnt or 0),
        latest_ctl=last.ctl,
        latest_atl=last.atl,
        latest_tsb=last.tsb,
        latest_ctl_date=last.date,
        daily_tss_on_model_date=float(last.daily_tss) if last.daily_tss is not None else None,
        runs_on_model_date=int(last.activity_count or 0),
        stats_on_model_date=_aggregate_run_stats(acts_model_day),
        stats_7_days_ending_model_date=_aggregate_run_stats(acts_7d),
        stats_ytd_utc=stats_ytd,
    )


@router.get("/recent-ids", response_model=List[int])
def recent_ids(limit: int = 10, db: Session = Depends(get_db)) -> List[int]:
    q = select(Activity.id).order_by(Activity.start_date_local.desc()).limit(min(max(limit, 1), 50))
    return list(db.execute(q).scalars().all())


def _mileage_bar_label(preset: str, bucket: MileageBucket, days_per_bucket: int) -> str:
    rolling = preset in ("7d", "4w", "30d")
    if rolling:
        if days_per_bucket == 1:
            return f"Day {bucket.ordinal}\n{bucket.start.strftime('%a %b %d')}"
        return f"Week {bucket.ordinal}\n{bucket.start.strftime('%b %d')}–{bucket.end.strftime('%b %d')}"
    if days_per_bucket == 1:
        return f"{bucket.start.strftime('%a')}\n{bucket.start.strftime('%b %d')}"
    return f"{bucket.start.strftime('%b %d')}–\n{bucket.end.strftime('%b %d')}"


class RollingMileBar(BaseModel):
    """week_number matches bucket ordinal (rolling: 1 = rightmost)."""

    week_number: int
    label: str
    start_date: str
    end_date: str
    total_miles: float


class RollingMileageResponse(BaseModel):
    range: str
    range_label: str
    window_start_utc: str
    window_end_utc: str
    buckets: int
    days_per_bucket: int
    window_stats: RunStatsBlock
    bars: List[RollingMileBar]


@router.get("/rolling-mileage-buckets", response_model=RollingMileageResponse)
def rolling_mileage_buckets(
    time_range: str = Query(DEFAULT_CHART_RANGE, alias="range"),
    db: Session = Depends(get_db),
) -> RollingMileageResponse:
    """Histogram buckets depend on `range` query param (see /docs). UTC dates."""
    resolved = _resolve_chart_range_db(db, time_range)
    today = resolved.window_end
    earliest = min(b.start for b in resolved.mileage_buckets)
    cutoff_s = datetime.combine(earliest - timedelta(days=2), datetime.min.time().replace(tzinfo=UTC)).isoformat()
    activities = list(db.execute(select(Activity).where(Activity.start_date >= cutoff_s)).scalars().all())
    ws_d = resolved.window_start
    we_d = resolved.window_end
    acts_in_window = [
        a
        for a in activities
        if (ad := _parse_activity_utc_date(a)) is not None and ws_d <= ad <= we_d
    ]
    window_stats = _aggregate_run_stats(acts_in_window)

    out_bars: List[RollingMileBar] = []
    for bucket in resolved.mileage_buckets:
        total_m = 0.0
        for a in activities:
            ad = _parse_activity_utc_date(a)
            if ad is None or ad < bucket.start or ad > bucket.end:
                continue
            total_m += float(a.distance_m or 0) / MILE_M
        out_bars.append(
            RollingMileBar(
                week_number=bucket.ordinal,
                label=_mileage_bar_label(resolved.preset, bucket, resolved.days_per_bucket),
                start_date=bucket.start.isoformat(),
                end_date=bucket.end.isoformat(),
                total_miles=round(total_m, 2),
            )
        )

    return RollingMileageResponse(
        range=resolved.preset,
        range_label=resolved.label,
        window_start_utc=resolved.window_start.isoformat(),
        window_end_utc=today.isoformat(),
        buckets=len(out_bars),
        days_per_bucket=resolved.days_per_bucket,
        window_stats=window_stats,
        bars=out_bars,
    )


class WeeklyMileBar(BaseModel):
    year: int
    week: int
    label: str
    distance_m: float
    distance_miles: float


class WeeklyMileageResponse(BaseModel):
    weeks: int
    bars: List[WeeklyMileBar]


@router.get("/weekly-mileage", response_model=WeeklyMileageResponse)
def weekly_mileage(weeks: int = 12, db: Session = Depends(get_db)) -> WeeklyMileageResponse:
    weeks = min(max(weeks, 1), 52)
    cutoff = datetime.now(UTC) - timedelta(weeks=weeks)
    cutoff_s = cutoff.isoformat()
    rows = db.execute(
        select(Activity.start_date, Activity.distance_m).where(Activity.start_date >= cutoff_s)
    ).all()
    by_w: dict[tuple[int, int], float] = defaultdict(float)
    for sd, dist_m in rows:
        try:
            raw = str(sd).replace("Z", "+00:00")
            if "+" not in raw and raw.count("-") >= 3:
                raw = raw + "+00:00"
            dt = datetime.fromisoformat(raw)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=UTC)
            d = dt.astimezone(UTC).date()
        except ValueError:
            continue
        iso = d.isocalendar()
        by_w[(iso.year, iso.week)] += float(dist_m or 0)

    bars: List[WeeklyMileBar] = []
    for (y, w), dm in sorted(by_w.items(), key=lambda x: (x[0][0], x[0][1])):
        bars.append(
            WeeklyMileBar(
                year=y,
                week=w,
                label=f"{y} W{w:02d}",
                distance_m=dm,
                distance_miles=round(dm / MILE_M, 2),
            )
        )
    return WeeklyMileageResponse(weeks=weeks, bars=bars)


class ZoneAggregate(BaseModel):
    zone_number: int
    zone_name: str
    time_in_zone_sec: int
    pct: float


class ZoneTotalsResponse(BaseModel):
    range: str
    range_label: str
    window_start_utc: str
    window_end_utc: str
    activities_in_window: int
    activities_with_zones: int
    zones: List[ZoneAggregate]
    total_sec: int


@router.get("/zone-totals", response_model=ZoneTotalsResponse)
def zone_totals(
    time_range: str = Query(DEFAULT_CHART_RANGE, alias="range"),
    db: Session = Depends(get_db),
) -> ZoneTotalsResponse:
    """
    Sum time-in-HR-zone for activities whose **UTC start date** falls in the same window as
    `rolling-mileage-buckets` for the same `range` value.
    """
    resolved = _resolve_chart_range_db(db, time_range)
    start_d = resolved.window_start
    today = resolved.window_end
    cutoff_s = datetime.combine(start_d - timedelta(days=2), datetime.min.time().replace(tzinfo=UTC)).isoformat()
    candidates = list(db.execute(select(Activity).where(Activity.start_date >= cutoff_s)).scalars().all())
    in_window = [
        a
        for a in candidates
        if (d := _parse_activity_utc_date(a)) is not None and start_d <= d <= today
    ]
    ids = {a.id for a in in_window}
    if not ids:
        return ZoneTotalsResponse(
            range=resolved.preset,
            range_label=resolved.label,
            window_start_utc=start_d.isoformat(),
            window_end_utc=today.isoformat(),
            activities_in_window=0,
            activities_with_zones=0,
            zones=[],
            total_sec=0,
        )

    q = (
        select(
            HrZoneDistribution.zone_number,
            func.max(HrZoneDistribution.zone_name).label("zname"),
            func.sum(HrZoneDistribution.time_in_zone_sec).label("sec"),
        )
        .where(HrZoneDistribution.activity_id.in_(ids))
        .group_by(HrZoneDistribution.zone_number)
        .order_by(HrZoneDistribution.zone_number)
    )
    rows = db.execute(q).all()
    zid_rows = db.execute(
        select(HrZoneDistribution.activity_id).where(HrZoneDistribution.activity_id.in_(ids)).distinct()
    ).all()
    zids = {int(r[0]) for r in zid_rows}
    total = int(sum(int(r.sec or 0) for r in rows))
    zones: List[ZoneAggregate] = []
    for r in rows:
        sec = int(r.sec or 0)
        pct = (sec / total) if total > 0 else 0.0
        zones.append(
            ZoneAggregate(
                zone_number=int(r.zone_number),
                zone_name=str(r.zname or f"Z{r.zone_number}"),
                time_in_zone_sec=sec,
                pct=round(pct, 4),
            )
        )
    return ZoneTotalsResponse(
        range=resolved.preset,
        range_label=resolved.label,
        window_start_utc=start_d.isoformat(),
        window_end_utc=today.isoformat(),
        activities_in_window=len(in_window),
        activities_with_zones=len(zids),
        zones=zones,
        total_sec=total,
    )


class TrainingLoadPoint(BaseModel):
    date: str
    ctl: Optional[float]
    atl: Optional[float]
    tsb: Optional[float]


class TrainingLoadCurveResponse(BaseModel):
    range: str
    range_label: str
    window_start_utc: str
    window_end_utc: str
    days: int
    points: List[TrainingLoadPoint]


@router.get("/training-load-curve", response_model=TrainingLoadCurveResponse)
def training_load_curve(
    time_range: str = Query(DEFAULT_CHART_RANGE, alias="range"),
    db: Session = Depends(get_db),
) -> TrainingLoadCurveResponse:
    resolved = _resolve_chart_range_db(db, time_range)
    start_s = resolved.training_load_start.isoformat()
    end_s = resolved.window_end.isoformat()
    rows = db.execute(
        select(DailyTrainingLoad)
        .where(DailyTrainingLoad.date >= start_s, DailyTrainingLoad.date <= end_s)
        .order_by(DailyTrainingLoad.date.asc())
    ).scalars().all()
    points = [
        TrainingLoadPoint(
            date=r.date,
            ctl=r.ctl,
            atl=r.atl,
            tsb=r.tsb,
        )
        for r in rows
    ]
    tls = resolved.training_load_start
    we = resolved.window_end
    span_days = max(1, (we - tls).days + 1)
    return TrainingLoadCurveResponse(
        range=resolved.preset,
        range_label=resolved.label,
        window_start_utc=tls.isoformat(),
        window_end_utc=we.isoformat(),
        days=span_days,
        points=points,
    )
