"""TSS and CTL/ATL/TSB — Section 5.2."""

from __future__ import annotations

from datetime import datetime
from typing import Optional

import pandas as pd
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from runscope.db.database import get_setting
from runscope.db.models import Activity, DailyTrainingLoad


def compute_hr_tss(moving_time_sec: int, avg_hr: float, lthr: float) -> float:
    if lthr <= 0 or avg_hr <= 0 or moving_time_sec <= 0:
        return 0.0
    hr_if = avg_hr / lthr
    return (moving_time_sec * (hr_if**2) * 100.0) / 3600.0


def compute_rtss_estimate(moving_time_sec: int) -> float:
    """Pace-based TSS placeholder when HR unavailable — moderate hourly load."""
    if moving_time_sec <= 0:
        return 0.0
    return (moving_time_sec / 3600.0) * 65.0


def assign_activity_tss(session: Session, activity: Activity, streams_df: Optional[pd.DataFrame]) -> None:
    lthr_s = get_setting(session, "lthr")
    lthr = float(lthr_s) if lthr_s else 165.0

    avg_hr = activity.avg_heartrate
    if streams_df is not None and not streams_df.empty and "heartrate" in streams_df.columns:
        hr = streams_df["heartrate"].dropna()
        if len(hr) > 0:
            avg_hr = float(hr.mean())

    if avg_hr and avg_hr > 0 and activity.data_quality != "minimal":
        activity.tss = compute_hr_tss(activity.moving_time_sec, float(avg_hr), lthr)
    elif activity.moving_time_sec > 0:
        activity.tss = compute_rtss_estimate(activity.moving_time_sec)
    else:
        activity.tss = 0.0


def activity_local_date(activity: Activity) -> str:
    """YYYY-MM-DD from start_date_local."""
    s = activity.start_date_local or activity.start_date
    if not s:
        return datetime.utcnow().strftime("%Y-%m-%d")
    if "T" in s:
        return s.split("T", 1)[0]
    return s[:10]


def recalculate_daily_training_load(session: Session) -> None:
    """Rebuild daily_tss sums and CTL/ATL/TSB for all dates with activities."""
    session.execute(delete(DailyTrainingLoad))
    session.commit()

    rows = session.execute(select(Activity).order_by(Activity.start_date)).scalars().all()
    by_date: dict[str, list[Activity]] = {}
    for a in rows:
        if a.tss is None:
            continue
        d = activity_local_date(a)
        by_date.setdefault(d, []).append(a)

    dates_sorted = sorted(by_date.keys())
    ctl = 0.0
    atl = 0.0

    for d in dates_sorted:
        acts = by_date[d]
        daily_tss = sum(float(a.tss or 0) for a in acts)
        ctl = ctl + (daily_tss - ctl) / 42.0
        atl = atl + (daily_tss - atl) / 7.0
        tsb = ctl - atl
        session.add(
            DailyTrainingLoad(
                date=d,
                daily_tss=daily_tss,
                ctl=ctl,
                atl=atl,
                tsb=tsb,
                ramp_rate=None,
                activity_count=len(acts),
            )
        )
    session.commit()
