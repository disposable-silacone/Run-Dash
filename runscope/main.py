"""FastAPI entry — Section 2.2."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from runscope import config
from runscope.api import routes_activities, routes_dashboard, routes_gear, routes_predictions, routes_sync
from runscope.db.database import SessionLocal, get_setting, init_db

STATIC_DIR = Path(__file__).resolve().parent / "static"
log = logging.getLogger("runscope.scheduler")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    sched = None
    if config.STRAVA_SYNC_SCHEDULER_ENABLED:
        from apscheduler.schedulers.background import BackgroundScheduler

        from runscope.core.strava_sync import sync_new_strava_activities

        def poll_interval_sec() -> int:
            try:
                with SessionLocal() as s:
                    v = get_setting(s, "polling_interval")
                    if v:
                        return max(config.SCHEDULER_MIN_INTERVAL_SEC, int(v))
            except (TypeError, ValueError):
                pass
            return max(config.SCHEDULER_MIN_INTERVAL_SEC, int(config.POLLING_INTERVAL_SEC))

        def sync_job() -> None:
            try:
                with SessionLocal() as s:
                    sync_new_strava_activities(s)
            except Exception:
                log.exception("Scheduled Strava sync failed")

        sched = BackgroundScheduler()
        interval = poll_interval_sec()
        sched.add_job(
            sync_job,
            "interval",
            seconds=interval,
            id="strava_sync",
            coalesce=True,
            max_instances=1,
        )
        sched.start()
        log.info("Strava background sync every %s s (disable with STRAVA_SYNC_SCHEDULER_ENABLED=false)", interval)
    yield
    if sched is not None:
        sched.shutdown(wait=False)


app = FastAPI(title="RunScope", description="Local running dashboard", lifespan=lifespan)

app.include_router(routes_activities.router)
app.include_router(routes_dashboard.router)
app.include_router(routes_sync.router)
app.include_router(routes_gear.router)
app.include_router(routes_predictions.router)

if STATIC_DIR.is_dir():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def root():
    index = STATIC_DIR / "index.html"
    if index.is_file():
        return FileResponse(index)
    return {"message": "RunScope API", "docs": "/docs"}
