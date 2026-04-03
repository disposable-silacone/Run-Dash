"""Race-time estimates from recent training shape (Riegel extrapolation)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from runscope import config
from runscope.db.models import Activity

# Standard race distances (meters)
EVENTS: Tuple[Tuple[str, float], ...] = (
    ("5K", 5000.0),
    ("10K", 10000.0),
    ("10 mile", 10 * 1609.344),
    ("Half marathon", 21097.5),
    ("Marathon", 42195.0),
)

RIEGEL_EXPONENT = 1.06
MIN_REF_DISTANCE_M = 3000.0
# Prefer ranking fitness on runs at least this long (implies 10K extrapolation is meaningful).
RANK_MIN_DISTANCE_M = 5000.0
MATCH_TOLERANCE = 0.03
# Only runs on/after this UTC day count toward "current fitness" for the reference run.
RECENT_FITNESS_DAYS = 84


def _supported(a: Activity) -> bool:
    return (a.activity_type or "") in config.SUPPORTED_ACTIVITY_TYPES


def _utc_date(a: Activity) -> Optional[date]:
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


def _riegel(t1: float, d1: float, d2: float) -> float:
    if d1 <= 0 or d2 <= 0 or t1 <= 0:
        return 0.0
    return t1 * ((d2 / d1) ** RIEGEL_EXPONENT)


def _pick_fitness_reference(activities: List[Activity]) -> Optional[Activity]:
    """
    Choose the run that implies the fastest equivalent 10K (via Riegel), among qualifying runs.
    Favors longer efforts (>= RANK_MIN_DISTANCE_M) when available.
    """
    candidates: List[Activity] = []
    for a in activities:
        if not _supported(a):
            continue
        d = float(a.distance_m or 0)
        t = int(a.moving_time_sec or 0)
        if d < MIN_REF_DISTANCE_M or t <= 0:
            continue
        candidates.append(a)
    if not candidates:
        return None
    pool = [a for a in candidates if float(a.distance_m or 0) >= RANK_MIN_DISTANCE_M]
    if not pool:
        pool = candidates
    equiv_10k_m = 10000.0
    return min(pool, key=lambda a: _riegel(float(a.moving_time_sec), float(a.distance_m or 0), equiv_10k_m))


def _match_distance(dist_m: float, target_m: float) -> bool:
    if target_m <= 0:
        return False
    return abs(dist_m - target_m) / target_m <= MATCH_TOLERANCE


@dataclass
class MatchedEffort:
    event: str
    activity_id: int
    name: str
    start_date_local: str
    distance_m: float
    moving_time_sec: int


@dataclass
class PredictionRow:
    event: str
    distance_m: float
    time_sec: float
    source: str  # "recent_fitness_riegel"


@dataclass
class PredictionResult:
    reference: Optional[Activity]
    predictions: List[PredictionRow]
    matched_efforts: List[MatchedEffort]
    recent_window_start_utc: date
    recent_window_end_utc: date
    used_recent_pool: bool


def _collect_matched_efforts(activities: List[Activity]) -> List[MatchedEffort]:
    matched: List[MatchedEffort] = []
    for event_name, target_m in EVENTS:
        best: Optional[Activity] = None
        best_pace = 1e18
        for a in activities:
            if not _supported(a):
                continue
            d = float(a.distance_m or 0)
            t = int(a.moving_time_sec or 0)
            if not _match_distance(d, target_m) or t <= 0:
                continue
            pace = t / d
            if pace < best_pace:
                best_pace = pace
                best = a
        if best is not None:
            matched.append(
                MatchedEffort(
                    event=event_name,
                    activity_id=best.id,
                    name=best.name or "",
                    start_date_local=best.start_date_local or "",
                    distance_m=float(best.distance_m or 0),
                    moving_time_sec=int(best.moving_time_sec or 0),
                )
            )
    return matched


def compute_predictions(session: Session) -> PredictionResult:
    activities = list(
        session.execute(select(Activity).order_by(Activity.start_date.desc())).scalars().all()
    )
    matched = _collect_matched_efforts(activities)

    today = datetime.now(UTC).date()
    recent_start = today - timedelta(days=RECENT_FITNESS_DAYS - 1)
    recent = [
        a
        for a in activities
        if (d := _utc_date(a)) is not None and recent_start <= d <= today
    ]

    ref = _pick_fitness_reference(recent)
    used_recent = ref is not None
    if ref is None:
        ref = _pick_fitness_reference(activities)

    preds: List[PredictionRow] = []
    if ref is None:
        return PredictionResult(
            reference=None,
            predictions=[],
            matched_efforts=matched,
            recent_window_start_utc=recent_start,
            recent_window_end_utc=today,
            used_recent_pool=False,
        )

    d1 = float(ref.distance_m or 0)
    t1 = float(ref.moving_time_sec or 0)
    if d1 <= 0 or t1 <= 0:
        return PredictionResult(
            reference=ref,
            predictions=[],
            matched_efforts=matched,
            recent_window_start_utc=recent_start,
            recent_window_end_utc=today,
            used_recent_pool=used_recent,
        )

    for event_name, target_m in EVENTS:
        preds.append(
            PredictionRow(
                event=event_name,
                distance_m=target_m,
                time_sec=_riegel(t1, d1, target_m),
                source="recent_fitness_riegel",
            )
        )

    return PredictionResult(
        reference=ref,
        predictions=preds,
        matched_efforts=matched,
        recent_window_start_utc=recent_start,
        recent_window_end_utc=today,
        used_recent_pool=used_recent,
    )
