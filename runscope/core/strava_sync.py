"""Pull new Strava activities into the local DB (detail + streams)."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session
from stravalib.exc import RateLimitExceeded

from runscope import config
from runscope.core.strava_auth import get_strava_client
from runscope.core.strava_streams import STREAM_TYPES, strava_streams_to_dataframe
from runscope.core.stream_processor import process_activity_streams
from runscope.core.training_load import assign_activity_tss, recalculate_daily_training_load
from runscope.db.models import Activity
from runscope.scripts.import_strava_export import (
    assess_data_quality,
    classify_device,
    update_max_hr_observed,
)

log = logging.getLogger(__name__)

# Cap how many brand-new activities one sync can import (each needs ~2 API calls).
MAX_NEW_ACTIVITIES_PER_SYNC = 30
# How far back to scan when the DB has no rows yet.
INITIAL_LOOKBACK_DAYS = 30


def _activity_type_str(t: Any) -> str:
    if t is None:
        return "Run"
    r = getattr(t, "root", None)
    if r is not None:
        return str(r)
    return str(t)


def _meters(x: Any) -> float:
    if x is None:
        return 0.0
    return float(x)


def _dur_sec(x: Any) -> int:
    if x is None:
        return 0
    return int(x)


def _parse_latest_start_utc(session: Session) -> Optional[datetime]:
    q = select(Activity.start_date).order_by(Activity.start_date.desc()).limit(1)
    row = session.execute(q).scalar_one_or_none()
    if not row:
        return None
    s = str(row).strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def activity_from_strava_detail(session: Session, d: Any) -> Activity:
    start_utc = d.start_date
    if start_utc is None:
        start_utc = datetime.now(UTC)
    elif start_utc.tzinfo is None:
        start_utc = start_utc.replace(tzinfo=UTC)
    else:
        start_utc = start_utc.astimezone(UTC)

    start_local = d.start_date_local
    if start_local is None:
        start_local_s = start_utc.isoformat()
    elif start_local.tzinfo is None:
        start_local_s = start_local.isoformat()
    else:
        start_local_s = start_local.isoformat()

    moving = _dur_sec(d.moving_time)
    elapsed = _dur_sec(d.elapsed_time) or moving
    dist_m = _meters(d.distance)
    atype = _activity_type_str(d.type)

    poly = None
    if d.map is not None:
        poly = d.map.summary_polyline or d.map.polyline

    gear_id = None
    if d.gear_id is not None:
        gear_id = str(d.gear_id).strip()

    avg_hr = float(d.average_heartrate) if d.average_heartrate is not None else None
    max_hr = int(d.max_heartrate) if d.max_heartrate is not None else None
    avg_cad = float(d.average_cadence) if d.average_cadence is not None else None

    calories = None
    if d.calories is not None:
        try:
            calories = int(d.calories)
        except (TypeError, ValueError):
            calories = None

    elev = _meters(d.total_elevation_gain) if d.total_elevation_gain is not None else None
    if elev == 0.0:
        elev = None

    now = datetime.now(UTC).isoformat()
    max_spd = None
    if d.max_speed is not None:
        try:
            max_spd = float(d.max_speed)
        except (TypeError, ValueError):
            max_spd = None

    return Activity(
        id=int(d.id),
        name=(d.name or f"Activity {d.id}"),
        description=d.description,
        activity_type=atype,
        start_date=start_utc.isoformat(),
        start_date_local=start_local_s,
        timezone=d.timezone,
        elapsed_time_sec=elapsed or moving,
        moving_time_sec=moving or elapsed,
        distance_m=dist_m,
        total_elevation_m=elev,
        avg_speed_mps=(dist_m / moving) if moving else None,
        max_speed_mps=max_spd,
        avg_heartrate=avg_hr,
        max_heartrate=max_hr,
        avg_cadence=avg_cad,
        calories=calories,
        suffer_score=None,
        avg_temp_c=None,
        weather_summary=None,
        gear_id=gear_id,
        strava_map_polyline=poly,
        has_streams=0,
        is_quality_effort=0,
        quality_effort_type=None,
        tss=None,
        device_source=classify_device(session, start_utc),
        data_quality="full",
        import_source="strava_api",
        notes=None,
        created_at=now,
        updated_at=now,
    )


@dataclass
class StravaSyncResult:
    imported: int = 0
    skipped_existing: int = 0
    skipped_type: int = 0
    failed: int = 0
    errors: List[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "imported": self.imported,
            "skipped_existing": self.skipped_existing,
            "skipped_type": self.skipped_type,
            "failed": self.failed,
            "errors": self.errors,
        }


def sync_new_strava_activities(session: Session) -> StravaSyncResult:
    """
    List Strava activities newer than the latest row in `activities`, import any
    supported types that are not already in the DB (detail + streams).
    """
    result = StravaSyncResult()
    client = get_strava_client()

    latest = _parse_latest_start_utc(session)
    if latest is None:
        after_dt = datetime.now(UTC) - timedelta(days=INITIAL_LOOKBACK_DAYS)
    else:
        after_dt = latest - timedelta(seconds=1)

    candidates: list[tuple[datetime, int]] = []
    try:
        for summary in client.get_activities(after=after_dt, limit=200):
            atype = _activity_type_str(summary.type)
            if atype not in config.SUPPORTED_ACTIVITY_TYPES:
                result.skipped_type += 1
                continue
            aid = int(summary.id)
            if session.get(Activity, aid) is not None:
                result.skipped_existing += 1
                continue
            sd = summary.start_date
            if sd is None:
                sd = datetime.now(UTC)
            elif sd.tzinfo is None:
                sd = sd.replace(tzinfo=UTC)
            else:
                sd = sd.astimezone(UTC)
            candidates.append((sd, aid))
    except RateLimitExceeded:
        raise

    candidates.sort(key=lambda x: x[0])
    ids_to_fetch = [aid for _, aid in candidates[:MAX_NEW_ACTIVITIES_PER_SYNC]]

    for aid in ids_to_fetch:
        if session.get(Activity, aid) is not None:
            continue
        try:
            detail = client.get_activity(aid)
            raw = client.get_activity_streams(aid, types=STREAM_TYPES)
        except RateLimitExceeded:
            raise
        except Exception as e:
            result.failed += 1
            msg = str(e)
            if len(result.errors) < 12:
                result.errors.append({"id": aid, "message": msg})
            log.warning("sync activity %s: %s", aid, e)
            continue

        df = strava_streams_to_dataframe(raw)
        try:
            act = activity_from_strava_detail(session, detail)
            session.add(act)
            session.flush()

            if df.empty:
                act.data_quality = "minimal"
                act.has_streams = 0
                act.updated_at = datetime.now(UTC).isoformat()
                assign_activity_tss(session, act, None)
                update_max_hr_observed(session, act.max_heartrate)
            else:
                dq = assess_data_quality(df, act.device_source or "")
                act.data_quality = dq
                act.updated_at = datetime.now(UTC).isoformat()
                process_activity_streams(session, act, df, dq)
                assign_activity_tss(session, act, df)
                update_max_hr_observed(session, act.max_heartrate)

            session.commit()
            result.imported += 1
            log.info("synced new activity %s", aid)
        except Exception as e:
            session.rollback()
            result.failed += 1
            msg = str(e)
            if len(result.errors) < 12:
                result.errors.append({"id": aid, "message": msg})
            log.exception("sync commit failed for %s", aid)

    if result.imported > 0:
        recalculate_daily_training_load(session)

    return result
