"""Engine, sessions, init, default settings."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Generator, Optional

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from runscope import config
from runscope.db.models import Base, UserSetting


def _sqlite_url(db_path: Path) -> str:
    return f"sqlite:///{db_path.as_posix()}"


engine = create_engine(
    _sqlite_url(config.DB_PATH),
    connect_args={"check_same_thread": False},
    echo=False,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def init_db() -> None:
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(bind=engine)
    seed_default_settings()


def seed_default_settings() -> None:
    defaults = {
        "max_hr": str(config.MAX_HR),
        "max_hr_observed": str(config.MAX_HR_OBSERVED),
        "resting_hr": str(config.RESTING_HR),
        "lthr": str(config.LTHR),
        "hr_zone_method": "custom",
        "hr_zone_1_min": "0",
        "hr_zone_1_max": "126",
        "hr_zone_2_min": "127",
        "hr_zone_2_max": "145",
        "hr_zone_3_min": "146",
        "hr_zone_3_max": "157",
        "hr_zone_4_min": "158",
        "hr_zone_4_max": "170",
        "hr_zone_5_min": "171",
        "hr_zone_5_max": "185",
        "preferred_units": "imperial",
        "split_unit": "mile",
        "shoe_retire_miles": str(config.DEFAULT_SHOE_RETIREMENT_MILES),
        "polling_interval": str(config.POLLING_INTERVAL_SEC),
        "strava_client_id": "",
        "strava_client_secret": "",
        "device_cutover_date": config.DEVICE_CUTOVER_DATE_ISO,
    }
    now = datetime.now(UTC).isoformat()
    with SessionLocal() as session:
        for key, value in defaults.items():
            existing = session.get(UserSetting, key)
            if existing is None:
                session.add(UserSetting(key=key, value=value, updated_at=now))
        session.commit()


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def get_setting(session: Session, key: str, default: Optional[str] = None) -> Optional[str]:
    row = session.get(UserSetting, key)
    if row is None:
        return default
    return row.value


def set_setting(session: Session, key: str, value: str, commit: bool = True) -> None:
    row = session.get(UserSetting, key)
    now = datetime.now(UTC).isoformat()
    if row is None:
        session.add(UserSetting(key=key, value=value, updated_at=now))
    else:
        row.value = value
        row.updated_at = now
    if commit:
        session.commit()
