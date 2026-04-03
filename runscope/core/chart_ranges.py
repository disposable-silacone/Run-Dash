"""Resolve dashboard chart presets to UTC date windows and mileage bucket lists."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import List, Optional, Tuple

# Preset keys accepted by API ?range=
CHART_RANGE_PRESETS = (
    "7d",
    "4w",
    "30d",
    "this_month",
    "last_month",
    "ytd",
    "all",
)

DEFAULT_CHART_RANGE = "ytd"


@dataclass(frozen=True)
class MileageBucket:
    """One bar on the mileage histogram (inclusive UTC dates)."""

    start: date
    end: date
    # 1 = most recent interval (right) for rolling presets; for calendar presets, 1 = oldest bar (left).
    ordinal: int


@dataclass(frozen=True)
class ResolvedChartRange:
    preset: str
    label: str
    window_start: date
    window_end: date
    # First date on the CTL/ATL/TSB chart. For `all`, earliest daily_training_load when known.
    training_load_start: date
    mileage_buckets: List[MileageBucket]
    days_per_bucket: int


def _month_start(d: date) -> date:
    return d.replace(day=1)


def _prev_month_bounds(today: date) -> Tuple[date, date]:
    first_this = _month_start(today)
    last_prev = first_this - timedelta(days=1)
    first_prev = last_prev.replace(day=1)
    return first_prev, last_prev


def _rolling_buckets(today: date, n_buckets: int, bucket_days: int) -> List[MileageBucket]:
    """Right-aligned: ordinal 1 = bucket ending on `today`."""
    out: List[MileageBucket] = []
    for bi in range(n_buckets - 1, -1, -1):
        end_d = today - timedelta(days=bi * bucket_days)
        start_d = end_d - timedelta(days=bucket_days - 1)
        out.append(MileageBucket(start=start_d, end=end_d, ordinal=bi + 1))
    return out


def _chronological_buckets(window_start: date, window_end: date, bucket_days: int) -> List[MileageBucket]:
    """Left to right = time order; ordinal 1 = first chunk at window_start."""
    out: List[MileageBucket] = []
    cur = window_start
    idx = 1
    while cur <= window_end:
        seg_end = min(cur + timedelta(days=bucket_days - 1), window_end)
        out.append(MileageBucket(start=cur, end=seg_end, ordinal=idx))
        idx += 1
        cur = seg_end + timedelta(days=1)
    return out


def _grow_bucket_days_if_too_many_bars(
    window_start: date, window_end: date, bucket_days: int, max_bars: int = 96
) -> int:
    span = (window_end - window_start).days + 1
    bd = bucket_days
    while (span + bd - 1) // bd > max_bars:
        bd += 7
    return bd


def resolve_chart_range(
    preset: str,
    today: date,
    min_activity_date: Optional[date],
    oldest_training_load_date: Optional[date],
) -> ResolvedChartRange:
    """
    All boundaries use UTC calendar dates (consistent with activity UTC day and stored CTL rows).
    """
    p = (preset or DEFAULT_CHART_RANGE).strip().lower()
    if p not in CHART_RANGE_PRESETS:
        p = DEFAULT_CHART_RANGE

    if p == "7d":
        ws = today - timedelta(days=6)
        we = today
        buckets = _rolling_buckets(today, 7, 1)
        return ResolvedChartRange(
            preset=p,
            label="Last 7 days",
            window_start=ws,
            window_end=we,
            training_load_start=ws,
            mileage_buckets=buckets,
            days_per_bucket=1,
        )

    if p == "4w":
        ws = today - timedelta(days=27)
        we = today
        buckets = _rolling_buckets(today, 4, 7)
        return ResolvedChartRange(
            preset=p,
            label="Last 4 weeks",
            window_start=ws,
            window_end=we,
            training_load_start=ws,
            mileage_buckets=buckets,
            days_per_bucket=7,
        )

    if p == "30d":
        ws = today - timedelta(days=29)
        we = today
        buckets = _rolling_buckets(today, 30, 1)
        return ResolvedChartRange(
            preset=p,
            label="Last 30 days",
            window_start=ws,
            window_end=we,
            training_load_start=ws,
            mileage_buckets=buckets,
            days_per_bucket=1,
        )

    if p == "this_month":
        ws = _month_start(today)
        we = today
        span = (we - ws).days + 1
        bd = 1 if span <= 31 else 7
        bd = _grow_bucket_days_if_too_many_bars(ws, we, bd)
        buckets = _chronological_buckets(ws, we, bd)
        return ResolvedChartRange(
            preset=p,
            label="This month (UTC)",
            window_start=ws,
            window_end=we,
            training_load_start=ws,
            mileage_buckets=buckets,
            days_per_bucket=bd,
        )

    if p == "last_month":
        ws, we = _prev_month_bounds(today)
        span = (we - ws).days + 1
        bd = 1 if span <= 31 else 7
        bd = _grow_bucket_days_if_too_many_bars(ws, we, bd)
        buckets = _chronological_buckets(ws, we, bd)
        return ResolvedChartRange(
            preset=p,
            label="Last month (UTC)",
            window_start=ws,
            window_end=we,
            training_load_start=ws,
            mileage_buckets=buckets,
            days_per_bucket=bd,
        )

    if p == "ytd":
        ws = date(today.year, 1, 1)
        we = today
        bd = 7
        bd = _grow_bucket_days_if_too_many_bars(ws, we, bd)
        buckets = _chronological_buckets(ws, we, bd)
        return ResolvedChartRange(
            preset=p,
            label="Year to date (UTC)",
            window_start=ws,
            window_end=we,
            training_load_start=ws,
            mileage_buckets=buckets,
            days_per_bucket=bd,
        )

    # all — mileage from first activity (or ~2y back); CTL from first training-load row when known
    if min_activity_date is None:
        ws = today - timedelta(days=730)
    else:
        ws = min(min_activity_date, today)
    we = today
    bd = 7
    bd = _grow_bucket_days_if_too_many_bars(ws, we, bd, max_bars=104)
    buckets = _chronological_buckets(ws, we, bd)
    tls = oldest_training_load_date if oldest_training_load_date is not None else ws
    if tls > today:
        tls = today
    return ResolvedChartRange(
        preset=p,
        label="All time",
        window_start=ws,
        window_end=we,
        training_load_start=tls,
        mileage_buckets=buckets,
        days_per_bucket=bd,
    )
