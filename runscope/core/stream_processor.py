"""Normalize streams, splits, zones, grade, moving — Section 5.1."""

from __future__ import annotations

import math
from typing import List, Optional

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

from runscope.db.models import Activity, ActivitySplit, ActivityStream, HrZoneDistribution
from runscope.core.zone_calculator import aggregate_time_in_zones, load_zones

MILE_M = 1609.344
KM_M = 1000.0


def _smooth_elevation(alt: pd.Series, window: int = 21) -> pd.Series:
    if alt.isna().all() or len(alt) < 3:
        return alt
    return alt.rolling(window=min(window, len(alt) // 2 * 2 + 1), center=True, min_periods=1).median()


def enrich_dataframe(df: pd.DataFrame, data_quality: str) -> pd.DataFrame:
    """Interpolate short gaps, grade, moving flag."""
    out = df.copy()
    if "time_offset_sec" not in out.columns:
        out["time_offset_sec"] = range(len(out))

    for col in ("latitude", "longitude", "altitude_m", "heartrate", "speed_mps", "distance_m", "cadence"):
        if col not in out.columns:
            out[col] = np.nan

    out["time_offset_sec"] = out["time_offset_sec"].astype(int)

    if data_quality in ("limited", "minimal"):
        out["altitude_m"] = _smooth_elevation(out["altitude_m"])

    out["heartrate"] = pd.to_numeric(out["heartrate"], errors="coerce").interpolate(
        limit_area="inside", limit=5
    )
    out["latitude"] = out["latitude"].interpolate(limit_area="inside", limit=5)
    out["longitude"] = out["longitude"].interpolate(limit_area="inside", limit=5)

    dist = pd.to_numeric(out["distance_m"], errors="coerce")
    if dist.isna().any() and dist.notna().any():
        dist = dist.interpolate(method="linear", limit_area="inside")
    dist = dist.ffill().bfill()
    # GPS jitter can make cumulative distance dip slightly; splits need monotonic distance
    out["distance_m"] = dist.cummax()

    alt = out["altitude_m"]
    ddist = dist.diff()
    dalt = alt.diff()
    grade = np.where((ddist.abs() > 0.5) & ddist.notna() & dalt.notna(), (dalt / ddist) * 100.0, np.nan)
    out["grade_pct"] = pd.Series(grade).rolling(window=5, center=True, min_periods=1).mean()

    spd = out["speed_mps"].fillna(0)
    if spd.notna().sum() == 0 and dist.notna().sum() > 2:
        dt = out["time_offset_sec"].diff().clip(lower=1)
        spd = ddist.clip(lower=0) / dt
        out["speed_mps"] = spd.fillna(0)

    moving = (out["speed_mps"].fillna(0) >= 0.5).astype(int)
    out["moving"] = moving

    if "temp_c" not in out.columns:
        out["temp_c"] = np.nan

    return out


def _segment_stats(
    sub: pd.DataFrame,
) -> dict:
    t0 = int(sub["time_offset_sec"].iloc[0])
    t1 = int(sub["time_offset_sec"].iloc[-1])
    elapsed = max(t1 - t0, 1)
    moving_time = elapsed

    dist_m = float(sub["distance_m"].iloc[-1] - sub["distance_m"].iloc[0]) if sub["distance_m"].notna().all() else 0.0
    if dist_m <= 0 and len(sub) > 1:
        dist_m = max(float(sub["distance_m"].diff().sum()), 0.0)

    avg_spd = float(sub["speed_mps"].replace(0, np.nan).mean()) if "speed_mps" in sub.columns else None
    hr = sub["heartrate"].dropna()
    avg_hr = float(hr.mean()) if len(hr) else None
    max_hr = int(hr.max()) if len(hr) else None
    cad = sub["cadence"].dropna()
    avg_cad = float(cad.mean()) if len(cad) else None
    alt = sub["altitude_m"].dropna()
    eg, el = 0.0, 0.0
    if len(alt) > 1:
        da = alt.diff().dropna()
        eg = float(da[da > 0].sum())
        el = float(-da[da < 0].sum())
    gr = sub["grade_pct"].dropna()
    avg_grade = float(gr.mean()) if len(gr) else None

    return {
        "elapsed_time_sec": elapsed,
        "moving_time_sec": moving_time,
        "distance_m": dist_m,
        "avg_speed_mps": avg_spd,
        "avg_heartrate": avg_hr,
        "max_heartrate": max_hr,
        "avg_cadence": avg_cad,
        "elevation_gain_m": eg,
        "elevation_loss_m": el,
        "avg_grade_pct": avg_grade,
    }


MIN_SPLIT_M = 80.0  # ignore tiny tail fragments


def _append_split(rows: List[dict], sn: int, unit: str, dist_m: float, seg: pd.DataFrame) -> None:
    if len(seg) < 2:
        return
    st = _segment_stats(seg)
    rows.append({"split_number": sn, "split_unit": unit, "distance_m": dist_m, **st})


def compute_splits(df: pd.DataFrame, split_unit: str) -> List[dict]:
    """Full-mile (or km) splits plus final partial; sub-unit runs become one segment."""
    unit_m = MILE_M if split_unit == "mile" else KM_M
    dist = df["distance_m"]
    if dist.isna().all() or len(df) < 2:
        return []

    d0 = float(dist.iloc[0])
    d_end = float(dist.iloc[-1])
    total = d_end - d0
    if total <= MIN_SPLIT_M:
        return []

    n_full = int(math.floor(total / unit_m))
    rows: List[dict] = []

    for sn in range(1, n_full + 1):
        prev_target = d0 + (sn - 1) * unit_m
        target = d0 + sn * unit_m
        i0 = int(dist.searchsorted(prev_target))
        i0 = min(max(i0, 0), len(df) - 2)
        idx = int(dist.searchsorted(target))
        idx = min(max(idx, 1), len(df) - 1)
        seg = df.iloc[i0 : idx + 1]
        _append_split(rows, sn, split_unit, unit_m, seg)

    remainder_start = d0 + n_full * unit_m
    remainder_m = d_end - remainder_start
    if remainder_m >= MIN_SPLIT_M:
        i0 = int(dist.searchsorted(remainder_start))
        i0 = min(max(i0, 0), len(df) - 2)
        seg = df.iloc[i0 : len(df)]
        _append_split(rows, n_full + 1, split_unit, remainder_m, seg)

    if not rows:
        seg = df
        _append_split(rows, 1, "segment", total, seg)

    return rows


def stream_elevation_gain_m(df: pd.DataFrame) -> float:
    """Positive vertical only from smoothed altitude (m)."""
    alt = pd.to_numeric(df["altitude_m"], errors="coerce")
    if alt.isna().all():
        return 0.0
    alt = alt.interpolate(limit_area="inside", limit=30).ffill().bfill()
    d = alt.diff()
    return float(d[d > 0].sum()) if len(d) else 0.0


def _cell(row: pd.Series, key: str):
    if key not in row.index:
        return None
    v = row[key]
    return None if pd.isna(v) else v


def persist_streams(session: Session, activity_id: int, df: pd.DataFrame) -> None:
    session.query(ActivityStream).filter(ActivityStream.activity_id == activity_id).delete(synchronize_session=False)
    batch: List[dict] = []
    for _, row in df.iterrows():
        lat, lon, alt = _cell(row, "latitude"), _cell(row, "longitude"), _cell(row, "altitude_m")
        hr, cad = _cell(row, "heartrate"), _cell(row, "cadence")
        spd, dist = _cell(row, "speed_mps"), _cell(row, "distance_m")
        gr, tc, mv = _cell(row, "grade_pct"), _cell(row, "temp_c"), _cell(row, "moving")
        batch.append(
            {
                "activity_id": activity_id,
                "time_offset_sec": int(row["time_offset_sec"]),
                "latitude": float(lat) if lat is not None else None,
                "longitude": float(lon) if lon is not None else None,
                "altitude_m": float(alt) if alt is not None else None,
                "heartrate": int(hr) if hr is not None else None,
                "cadence": int(cad) if cad is not None else None,
                "speed_mps": float(spd) if spd is not None else None,
                "distance_m": float(dist) if dist is not None else None,
                "grade_pct": float(gr) if gr is not None else None,
                "temp_c": float(tc) if tc is not None else None,
                "moving": int(mv) if mv is not None else None,
            }
        )
    if batch:
        session.bulk_insert_mappings(ActivityStream, batch)


def persist_splits(session: Session, activity_id: int, split_rows: List[dict]) -> None:
    session.query(ActivitySplit).filter(ActivitySplit.activity_id == activity_id).delete(synchronize_session=False)
    for s in split_rows:
        session.add(
            ActivitySplit(
                activity_id=activity_id,
                split_number=s["split_number"],
                split_unit=s["split_unit"],
                distance_m=s["distance_m"],
                elapsed_time_sec=s["elapsed_time_sec"],
                moving_time_sec=s["moving_time_sec"],
                avg_speed_mps=s.get("avg_speed_mps"),
                avg_heartrate=s.get("avg_heartrate"),
                max_heartrate=s.get("max_heartrate"),
                avg_cadence=s.get("avg_cadence"),
                elevation_gain_m=s.get("elevation_gain_m"),
                elevation_loss_m=s.get("elevation_loss_m"),
                avg_grade_pct=s.get("avg_grade_pct"),
            )
        )


def persist_zones(session: Session, activity_id: int, df: pd.DataFrame) -> None:
    session.query(HrZoneDistribution).filter(HrZoneDistribution.activity_id == activity_id).delete(
        synchronize_session=False
    )
    hr_series = pd.to_numeric(df["heartrate"], errors="coerce")
    with_hr = int(hr_series.notna().sum())
    if with_hr < max(15, int(len(df) * 0.08)):
        return
    zones = load_zones(session)
    hrs = [int(x) if pd.notna(x) else None for x in df["heartrate"].tolist()]
    total = len(df)
    if total == 0:
        return
    for zn, name, zmin, zmax, sec, pct in aggregate_time_in_zones(hrs, zones, total):
        session.add(
            HrZoneDistribution(
                activity_id=activity_id,
                zone_number=zn,
                zone_name=name,
                zone_min_bpm=zmin,
                zone_max_bpm=zmax,
                time_in_zone_sec=sec,
                pct_of_total=float(pct),
            )
        )


def process_activity_streams(
    session: Session,
    activity: Activity,
    df: pd.DataFrame,
    data_quality: str,
) -> pd.DataFrame:
    """Enrich, persist streams, splits, zones; set activity.has_streams."""
    if df is None or df.empty:
        activity.has_streams = 0
        return df

    split_unit = "mile"
    from runscope.db.database import get_setting

    su = get_setting(session, "split_unit")
    if su == "km":
        split_unit = "km"

    enriched = enrich_dataframe(df, data_quality)
    persist_streams(session, activity.id, enriched)
    splits = compute_splits(enriched, split_unit)
    if activity.avg_heartrate:
        ah = float(activity.avg_heartrate)
        for s in splits:
            if s.get("avg_heartrate") is None:
                s["avg_heartrate"] = ah
            if s.get("max_heartrate") is None and activity.max_heartrate:
                s["max_heartrate"] = int(activity.max_heartrate)
    persist_splits(session, activity.id, splits)
    persist_zones(session, activity.id, enriched)
    if activity.total_elevation_m is None:
        eg = stream_elevation_gain_m(enriched)
        if eg > 0:
            activity.total_elevation_m = eg
    activity.has_streams = 1
    session.flush()
    return enriched
