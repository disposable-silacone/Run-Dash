"""SQLAlchemy ORM models — mirrors Section 3 schema."""

from __future__ import annotations

from typing import List, Optional

from sqlalchemy import ForeignKey, Float, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class Gear(Base):
    __tablename__ = "gear"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    brand: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    model: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    total_distance_m: Mapped[float] = mapped_column(Float, default=0)
    retired: Mapped[int] = mapped_column(Integer, default=0)
    retirement_distance_m: Mapped[float] = mapped_column(Float, default=804672)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class Activity(Base):
    __tablename__ = "activities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    activity_type: Mapped[str] = mapped_column(Text, nullable=False)
    start_date: Mapped[str] = mapped_column(Text, nullable=False)
    start_date_local: Mapped[str] = mapped_column(Text, nullable=False)
    timezone: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    elapsed_time_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    moving_time_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    distance_m: Mapped[float] = mapped_column(Float, nullable=False)
    total_elevation_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    avg_speed_mps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    max_speed_mps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    avg_heartrate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    max_heartrate: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    avg_cadence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    calories: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    suffer_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    avg_temp_c: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    weather_summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    gear_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    strava_map_polyline: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    has_streams: Mapped[int] = mapped_column(Integer, default=0)
    is_quality_effort: Mapped[int] = mapped_column(Integer, default=0)
    quality_effort_type: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tss: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    device_source: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    data_quality: Mapped[str] = mapped_column(Text, default="full")
    import_source: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    updated_at: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    streams: Mapped[List["ActivityStream"]] = relationship(
        back_populates="activity", cascade="all, delete-orphan"
    )
    splits: Mapped[List["ActivitySplit"]] = relationship(
        back_populates="activity", cascade="all, delete-orphan"
    )
    laps: Mapped[List["ActivityLap"]] = relationship(
        back_populates="activity", cascade="all, delete-orphan"
    )
    zone_rows: Mapped[List["HrZoneDistribution"]] = relationship(
        back_populates="activity", cascade="all, delete-orphan"
    )


class ActivityStream(Base):
    __tablename__ = "activity_streams"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    activity_id: Mapped[int] = mapped_column(Integer, ForeignKey("activities.id", ondelete="CASCADE"), nullable=False)
    time_offset_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    altitude_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    heartrate: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cadence: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    speed_mps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    distance_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    grade_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    temp_c: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    moving: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    activity: Mapped["Activity"] = relationship(back_populates="streams")


class ActivitySplit(Base):
    __tablename__ = "activity_splits"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    activity_id: Mapped[int] = mapped_column(Integer, ForeignKey("activities.id", ondelete="CASCADE"), nullable=False)
    split_number: Mapped[int] = mapped_column(Integer, nullable=False)
    split_unit: Mapped[str] = mapped_column(Text, nullable=False, default="mile")
    distance_m: Mapped[float] = mapped_column(Float, nullable=False)
    elapsed_time_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    moving_time_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    avg_speed_mps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    avg_heartrate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    max_heartrate: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    avg_cadence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    elevation_gain_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    elevation_loss_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    avg_grade_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    activity: Mapped["Activity"] = relationship(back_populates="splits")


class ActivityLap(Base):
    __tablename__ = "activity_laps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    activity_id: Mapped[int] = mapped_column(Integer, ForeignKey("activities.id", ondelete="CASCADE"), nullable=False)
    lap_index: Mapped[int] = mapped_column(Integer, nullable=False)
    start_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    end_index: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    elapsed_time_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    moving_time_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    distance_m: Mapped[float] = mapped_column(Float, nullable=False)
    avg_speed_mps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    max_speed_mps: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    avg_heartrate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    max_heartrate: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    avg_cadence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_elevation_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lap_trigger: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    activity: Mapped["Activity"] = relationship(back_populates="laps")


class HrZoneDistribution(Base):
    __tablename__ = "hr_zone_distribution"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    activity_id: Mapped[int] = mapped_column(Integer, ForeignKey("activities.id", ondelete="CASCADE"), nullable=False)
    zone_number: Mapped[int] = mapped_column(Integer, nullable=False)
    zone_name: Mapped[str] = mapped_column(Text, nullable=False)
    zone_min_bpm: Mapped[int] = mapped_column(Integer, nullable=False)
    zone_max_bpm: Mapped[int] = mapped_column(Integer, nullable=False)
    time_in_zone_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    pct_of_total: Mapped[float] = mapped_column(Float, nullable=False)

    activity: Mapped["Activity"] = relationship(back_populates="zone_rows")


class DailyTrainingLoad(Base):
    __tablename__ = "daily_training_load"

    date: Mapped[str] = mapped_column(String, primary_key=True)
    daily_tss: Mapped[float] = mapped_column(Float, default=0)
    ctl: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    atl: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tsb: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ramp_rate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    activity_count: Mapped[int] = mapped_column(Integer, default=0)


class QualityEffort(Base):
    __tablename__ = "quality_efforts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    activity_id: Mapped[int] = mapped_column(Integer, ForeignKey("activities.id", ondelete="CASCADE"), nullable=False)
    effort_type: Mapped[str] = mapped_column(Text, nullable=False)
    distance_m: Mapped[float] = mapped_column(Float, nullable=False)
    time_sec: Mapped[int] = mapped_column(Integer, nullable=False)
    pace_per_mile: Mapped[float] = mapped_column(Float, nullable=False)
    vdot: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    auto_detected: Mapped[int] = mapped_column(Integer, default=1)
    user_confirmed: Mapped[int] = mapped_column(Integer, default=0)
    detection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class RacePrediction(Base):
    __tablename__ = "race_predictions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    computed_date: Mapped[str] = mapped_column(Text, nullable=False)
    source_effort_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("quality_efforts.id"), nullable=True)
    method: Mapped[str] = mapped_column(Text, nullable=False)
    vdot_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    pred_5k_sec: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    pred_10k_sec: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    pred_10mi_sec: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    pred_half_sec: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    pred_marathon_sec: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    confidence: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class UserSetting(Base):
    __tablename__ = "user_settings"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
