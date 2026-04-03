"""
Fetch Strava activity streams for activities already in the DB (e.g. after bulk GPX import).

Typical cost: **1 read request per activity** (streams only). If you also refresh detail, use
--with-detail for **2 requests per activity**.

Respects STRAVA_READ_LIMIT_PER_15MIN (default 100); set to 300 in .env if your app allows it.
When the budget is nearly exhausted, the script sleeps ~15 minutes and continues.

  set PYTHONPATH=.
  python -m runscope.scripts.strava_limits
  python -m runscope.scripts.backfill_strava_streams
  python -m runscope.scripts.backfill_strava_streams --only-without-hr
  python -m runscope.scripts.backfill_strava_streams --limit 5
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from stravalib.exc import RateLimitExceeded

from runscope import config
from runscope.core.strava_auth import get_strava_client
from runscope.core.strava_streams import STREAM_TYPES, strava_streams_to_dataframe
from runscope.core.stream_processor import process_activity_streams
from runscope.core.training_load import assign_activity_tss, recalculate_daily_training_load
from runscope.db.database import SessionLocal, init_db
from runscope.db.models import Activity, ActivityStream

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("backfill_strava_streams")

# stravalib warns if client id not in env; refresh still works from tokens.json
os.environ.setdefault("SILENCE_TOKEN_WARNINGS", "true")


def _activity_needs_hr_backfill(session: Session, activity_id: int) -> bool:
    q = select(func.count()).select_from(ActivityStream).where(
        ActivityStream.activity_id == activity_id,
        ActivityStream.heartrate.isnot(None),
    )
    n = session.execute(q).scalar_one()
    return int(n or 0) < 10


def _sleep_rate_window() -> None:
    wait = int(os.environ.get("STRAVA_RATE_WINDOW_SLEEP_SEC", "960"))
    log.info("Approaching read budget — sleeping %s s (~%s min) for limit window.", wait, wait // 60)
    time.sleep(wait)


def backfill(
    session: Session,
    *,
    limit: int | None,
    only_without_hr: bool,
    with_detail: bool,
    dry_run: bool,
) -> tuple[int, int, int]:
    client = get_strava_client()
    budget = max(1, config.STRAVA_READ_LIMIT_PER_15MIN)
    calls = 0

    def track() -> None:
        nonlocal calls
        calls += 1
        if calls >= budget - max(5, budget // 20):
            _sleep_rate_window()
            calls = 0

    q = select(Activity).order_by(Activity.start_date.desc())
    if limit is not None:
        q = q.limit(limit)
    activities = list(session.execute(q).scalars().all())

    ok = skip = fail = 0
    for a in activities:
        if only_without_hr and not _activity_needs_hr_backfill(session, a.id):
            skip += 1
            continue

        if with_detail:
            try:
                detail = client.get_activity(a.id)
                track()
                if detail.average_heartrate is not None:
                    a.avg_heartrate = float(detail.average_heartrate)
                if detail.max_heartrate is not None:
                    a.max_heartrate = int(detail.max_heartrate)
                if getattr(detail, "calories", None) is not None:
                    a.calories = int(detail.calories)
            except Exception as e:
                log.warning("get_activity %s: %s", a.id, e)

        try:
            raw = client.get_activity_streams(a.id, types=STREAM_TYPES)
            track()
        except RateLimitExceeded:
            log.warning("Rate limit — sleeping and retrying once for activity %s", a.id)
            _sleep_rate_window()
            calls = 0
            try:
                raw = client.get_activity_streams(a.id, types=STREAM_TYPES)
                track()
            except Exception as e:
                log.warning("streams %s (after wait): %s", a.id, e)
                fail += 1
                continue
        except Exception as e:
            log.warning("streams %s: %s", a.id, e)
            fail += 1
            continue

        df = strava_streams_to_dataframe(raw)
        if df.empty:
            log.warning("Activity %s: empty streams", a.id)
            fail += 1
            continue

        if dry_run:
            log.info("DRY RUN %s: %s points, HR samples ~%s", a.id, len(df), df["heartrate"].notna().sum())
            ok += 1
            continue

        from runscope.scripts.import_strava_export import assess_data_quality

        dq = assess_data_quality(df, a.device_source or "")
        a.data_quality = dq
        a.import_source = "strava_api"
        a.updated_at = datetime.now(UTC).isoformat()

        process_activity_streams(session, a, df, dq)
        assign_activity_tss(session, a, df)
        session.commit()
        ok += 1
        log.info("OK %s (%s rows, quality=%s)", a.id, len(df), dq)

    return ok, skip, fail


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Backfill Strava streams for DB activities.")
    p.add_argument("--limit", type=int, default=None, help="Max activities to process")
    p.add_argument(
        "--only-without-hr",
        action="store_true",
        help="Skip activities that already have at least 10 stream points with HR",
    )
    p.add_argument(
        "--with-detail",
        action="store_true",
        help="Also call get_activity (extra 1 request per activity) to refresh summary fields",
    )
    p.add_argument("--dry-run", action="store_true", help="Fetch streams but do not write DB")
    args = p.parse_args(argv)

    init_db()
    with SessionLocal() as session:
        ok, skip, fail = backfill(
            session,
            limit=args.limit,
            only_without_hr=args.only_without_hr,
            with_detail=args.with_detail,
            dry_run=args.dry_run,
        )
    log.info("Done: updated=%s skipped=%s failed=%s", ok, skip, fail)
    if not args.dry_run:
        with SessionLocal() as session:
            recalculate_daily_training_load(session)
        log.info("Recalculated daily training load.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
