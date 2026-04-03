"""
Bulk import from unzipped Strava data export — Section 4.4.2.

Usage (from RunningDashboard folder, after pip install -r runscope/requirements.txt):
  set PYTHONPATH=.
  python -m runscope.scripts.import_strava_export "C:\\path\\to\\export_xxxxx"
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import UTC, datetime, timezone
from pathlib import Path
from typing import Any, Optional

import pandas as pd
from sqlalchemy.orm import Session

from runscope import config
from runscope.core.fit_parser import parse_fit_file
from runscope.core.gpx_parser import parse_gpx_file
from runscope.core.stream_processor import process_activity_streams
from runscope.core.training_load import assign_activity_tss, recalculate_daily_training_load
from runscope.db.database import SessionLocal, get_setting, init_db, set_setting
from runscope.db.models import Activity, Gear

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
log = logging.getLogger("import_strava_export")


def _find_col(df: pd.DataFrame, *candidates: str) -> Optional[str]:
    norm = {c.lower().replace(" ", "_"): c for c in df.columns}
    for cand in candidates:
        k = cand.lower().replace(" ", "_")
        if k in norm:
            return norm[k]
    return None


def parse_duration_seconds(val: Any) -> int:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return 0
    if isinstance(val, (int, float)):
        return int(val)
    s = str(val).strip()
    if not s:
        return 0
    if ":" in s:
        parts = [int(float(p)) for p in s.split(":")]
        if len(parts) == 3:
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
    try:
        return int(float(s))
    except ValueError:
        return 0


def distance_to_meters(val: Any, miles: bool) -> float:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return 0.0
    try:
        x = float(val)
    except (TypeError, ValueError):
        return 0.0
    if miles:
        return x * 1609.344
    return x * 1000.0


def _distance_is_miles(df: pd.DataFrame) -> bool:
    for c in df.columns:
        cl = c.lower()
        if "distance" in cl and "mi" in cl:
            return True
    return False


def _pick_strava_distance_column(df: pd.DataFrame) -> tuple[Optional[str], bool]:
    """Strava CSV duplicates Distance: summary (~km) vs Distance.1 (meters). Prefer meters."""
    for c in df.columns:
        if str(c).replace(" ", "") == "Distance.1":
            return c, False
    c = _find_col(df, "distance")
    return (c, True) if c else (None, True)


def _pick_strava_elapsed_column(df: pd.DataFrame) -> Optional[str]:
    for c in df.columns:
        if str(c).replace(" ", "") == "Elapsed Time.1":
            return c
    return _find_col(df, "elapsed_time", "elapsed")


def find_activity_file(activities_dir: Path, activity_id: int) -> Optional[Path]:
    aid = str(activity_id)
    for ext in (".fit", ".fit.gz", ".gpx", ".gpx.gz"):
        candidate = activities_dir / f"{aid}{ext}"
        if candidate.exists():
            return candidate
    if not activities_dir.exists():
        return None
    for candidate in activities_dir.rglob(f"{aid}.*"):
        name = candidate.name.lower()
        if name.endswith(".fit") or name.endswith(".fit.gz") or name.endswith(".gpx") or name.endswith(".gpx.gz"):
            return candidate
    return None


def classify_device(session: Session, activity_date: datetime) -> str:
    cut_s = get_setting(session, "device_cutover_date") or config.DEVICE_CUTOVER_DATE_ISO
    try:
        y, m, d = [int(x) for x in cut_s.split("-", 2)]
        cut = datetime(y, m, d, tzinfo=timezone.utc)
    except Exception:
        cut = datetime(2025, 12, 25, tzinfo=timezone.utc)
    ad = activity_date
    if ad.tzinfo is None:
        ad = ad.replace(tzinfo=timezone.utc)
    if ad < cut:
        return "phone_strava"
    return "garmin_watch"


def assess_data_quality(streams_df: pd.DataFrame, device_source: str) -> str:
    if streams_df is None or streams_df.empty:
        return "minimal"
    has_hr = "heartrate" in streams_df.columns and streams_df["heartrate"].notna().mean() > 0.5
    has_cadence = "cadence" in streams_df.columns and streams_df["cadence"].notna().mean() > 0.5
    has_gps = (
        "latitude" in streams_df.columns
        and streams_df["latitude"].notna().mean() > 0.5
        and "longitude" in streams_df.columns
        and streams_df["longitude"].notna().mean() > 0.5
    )
    if has_hr and has_cadence and has_gps:
        return "full"
    if has_gps:
        return "limited"
    return "minimal"


def update_max_hr_observed(session: Session, activity_max_hr: Optional[int]) -> None:
    if not activity_max_hr:
        return
    cur = get_setting(session, "max_hr_observed")
    try:
        cur_i = int(cur) if cur else 0
    except ValueError:
        cur_i = 0
    if activity_max_hr > cur_i:
        set_setting(session, "max_hr_observed", str(activity_max_hr), commit=False)
        log.info("New max HR observed: %s bpm (was %s)", activity_max_hr, cur_i)


def import_gear(session: Session, gear_path: Path) -> None:
    df = pd.read_csv(gear_path, encoding="utf-8", low_memory=False)
    id_col = _find_col(df, "gear_id", "id")
    name_col = _find_col(df, "name", "nickname", "gear_name")
    if not id_col or not name_col:
        log.warning("gear.csv missing expected columns; skipping gear import")
        return
    dist_col = _find_col(df, "distance", "total_distance")
    brand_col = _find_col(df, "brand")
    model_col = _find_col(df, "model")
    miles = _distance_is_miles(df)
    for _, row in df.iterrows():
        gid = str(row[id_col]).strip()
        if not gid or gid == "nan":
            continue
        name = str(row[name_col]) if pd.notna(row[name_col]) else "Shoe"
        dist_m = 0.0
        if dist_col and pd.notna(row.get(dist_col)):
            dist_m = distance_to_meters(row[dist_col], miles)
        brand = str(row[brand_col]) if brand_col and pd.notna(row.get(brand_col)) else None
        model = str(row[model_col]) if model_col and pd.notna(row.get(model_col)) else None
        existing = session.get(Gear, gid)
        if existing:
            existing.name = name
            existing.brand = brand
            existing.model = model
            existing.total_distance_m = dist_m
        else:
            session.add(
                Gear(
                    id=gid,
                    name=name,
                    brand=brand,
                    model=model,
                    total_distance_m=dist_m,
                )
            )
    session.commit()
    log.info("Imported gear rows from %s", gear_path)


def row_to_activity(session: Session, row: pd.Series, cols: dict) -> Activity:
    miles = cols["miles_flag"]
    aid = int(float(row[cols["id"]]))
    name = str(row[cols["name"]]) if cols["name"] and pd.notna(row.get(cols["name"])) else f"Activity {aid}"
    atype = str(row[cols["type"]]) if cols["type"] and pd.notna(row.get(cols["type"])) else "Run"
    desc_col = cols.get("desc")
    desc = str(row[desc_col]) if desc_col and pd.notna(row.get(desc_col)) else None

    date_col = cols["date"]
    raw_date = row[date_col]
    start_local = pd.to_datetime(raw_date, utc=False, errors="coerce")
    if pd.isna(start_local):
        start_local = datetime.now(UTC)
    start_date_utc = start_local
    if start_date_utc.tzinfo is None:
        start_date_utc = start_date_utc.replace(tzinfo=timezone.utc)
    else:
        start_date_utc = start_date_utc.astimezone(timezone.utc)

    elapsed = parse_duration_seconds(row.get(cols["elapsed"])) if cols["elapsed"] else 0
    moving = parse_duration_seconds(row.get(cols["moving"])) if cols["moving"] else elapsed

    dist_m = 0.0
    if cols["distance"]:
        dv = row.get(cols["distance"])
        if pd.notna(dv):
            if cols.get("distance_is_meters"):
                dist_m = float(dv)
            else:
                dist_m = distance_to_meters(dv, miles)

    elev_col = cols.get("elevation_gain")
    total_elev = None
    if elev_col and pd.notna(row.get(elev_col)):
        try:
            total_elev = float(row[elev_col])
        except (TypeError, ValueError):
            total_elev = None

    avg_hr_col = cols.get("avg_hr")
    max_hr_col = cols.get("max_hr")
    avg_hr = float(row[avg_hr_col]) if avg_hr_col and pd.notna(row.get(avg_hr_col)) else None
    max_hr = int(float(row[max_hr_col])) if max_hr_col and pd.notna(row.get(max_hr_col)) else None

    avg_cad_col = cols.get("avg_cadence")
    avg_cad = float(row[avg_cad_col]) if avg_cad_col and pd.notna(row.get(avg_cad_col)) else None

    cal_col = cols.get("calories")
    calories = int(float(row[cal_col])) if cal_col and pd.notna(row.get(cal_col)) else None

    gear_col = cols.get("gear_id")
    gear_id = None
    if gear_col and pd.notna(row.get(gear_col)):
        gval = row[gear_col]
        gear_id = str(gval).strip()
        if gear_id.endswith(".0"):
            gear_id = gear_id[:-2]

    device = classify_device(session, start_date_utc)

    return Activity(
        id=aid,
        name=name,
        description=desc,
        activity_type=atype,
        start_date=start_date_utc.isoformat(),
        start_date_local=start_local.isoformat(),
        timezone=None,
        elapsed_time_sec=elapsed or moving,
        moving_time_sec=moving or elapsed,
        distance_m=dist_m,
        total_elevation_m=total_elev,
        avg_speed_mps=(dist_m / moving) if moving else None,
        max_speed_mps=None,
        avg_heartrate=avg_hr,
        max_heartrate=max_hr,
        avg_cadence=avg_cad,
        calories=calories,
        suffer_score=None,
        avg_temp_c=None,
        weather_summary=None,
        gear_id=gear_id,
        strava_map_polyline=None,
        has_streams=0,
        is_quality_effort=0,
        quality_effort_type=None,
        tss=None,
        device_source=device,
        data_quality="full",
        import_source="strava_export",
        notes=None,
        created_at=datetime.now(UTC).isoformat(),
        updated_at=datetime.now(UTC).isoformat(),
    )


def import_export(export_path: Path, session: Session) -> int:
    export_path = export_path.resolve()
    csv_path = export_path / "activities.csv"
    if not csv_path.exists():
        raise FileNotFoundError(f"Missing activities.csv in {export_path}")

    df = pd.read_csv(csv_path, encoding="utf-8", low_memory=False)
    miles = _distance_is_miles(df)
    dist_col, dist_scaled = _pick_strava_distance_column(df)

    cols = {
        "id": _find_col(df, "activity_id", "id"),
        "name": _find_col(df, "activity_name", "name"),
        "type": _find_col(df, "activity_type", "type"),
        "date": _find_col(df, "activity_date", "date", "start_date_local"),
        "elapsed": _pick_strava_elapsed_column(df),
        "moving": _find_col(df, "moving_time", "moving"),
        "distance": dist_col,
        "distance_is_meters": not dist_scaled,
        "avg_hr": _find_col(df, "average_heart_rate", "avg_hr", "average_heartrate"),
        "max_hr": _find_col(df, "max_heart_rate.1", "max_heart_rate"),
        "avg_cadence": _find_col(df, "average_cadence", "avg_cadence"),
        "calories": _find_col(df, "calories"),
        "desc": _find_col(df, "activity_description", "description"),
        "gear_id": _find_col(df, "activity_gear", "gear", "gear_id"),
        "elevation_gain": _find_col(df, "elevation_gain"),
        "miles_flag": miles,
    }
    if not cols["id"] or not cols["date"]:
        raise ValueError("activities.csv must include Activity ID and Activity Date (or equivalent) columns")

    type_col = cols["type"]
    if type_col:
        mask = df[type_col].astype(str).isin(config.SUPPORTED_ACTIVITY_TYPES)
        df = df[mask]
    log.info("Found %s running rows in activities.csv", len(df))

    gear_csv = export_path / "gear.csv"
    if gear_csv.exists():
        import_gear(session, gear_csv)

    activities_dir = export_path / "activities"
    imported = 0

    for _, row in df.iterrows():
        try:
            aid = int(float(row[cols["id"]]))
        except (TypeError, ValueError):
            continue
        if session.get(Activity, aid) is not None:
            continue

        activity = row_to_activity(session, row, cols)
        fpath = find_activity_file(activities_dir, aid)
        streams_df = None
        import_src = "strava_export"

        if fpath is not None:
            try:
                name_lower = fpath.name.lower()
                if name_lower.endswith(".fit") or name_lower.endswith(".fit.gz"):
                    streams_df = parse_fit_file(fpath)
                    import_src = "fit_file"
                elif name_lower.endswith(".gpx") or name_lower.endswith(".gpx.gz"):
                    streams_df = parse_gpx_file(fpath)
                    import_src = "gpx_file"
            except Exception as e:
                log.warning("Parse failed for %s: %s", fpath, e)
                streams_df = None

        activity.import_source = import_src
        if streams_df is not None and not streams_df.empty:
            activity.data_quality = assess_data_quality(streams_df, activity.device_source or "")
        else:
            activity.data_quality = "minimal"

        session.add(activity)
        session.flush()

        enriched: Optional[pd.DataFrame] = None
        if streams_df is not None and not streams_df.empty:
            enriched = process_activity_streams(session, activity, streams_df, activity.data_quality)
        assign_activity_tss(session, activity, enriched if enriched is not None else streams_df)
        update_max_hr_observed(session, activity.max_heartrate)

        session.commit()
        imported += 1
        if imported % 50 == 0:
            log.info("Imported %s activities...", imported)

    recalculate_daily_training_load(session)
    log.info("Import complete: %s new activities.", imported)
    return imported


def main(argv: Optional[list[str]] = None) -> int:
    p = argparse.ArgumentParser(description="Import unzipped Strava export into RunScope SQLite DB.")
    p.add_argument("export_dir", type=Path, help="Path to unzipped Strava export folder")
    args = p.parse_args(argv)

    init_db()
    export_dir = args.export_dir
    if not export_dir.is_dir():
        log.error("Not a directory: %s", export_dir)
        return 1

    with SessionLocal() as session:
        try:
            import_export(export_dir, session)
        except Exception as e:
            log.exception("Import failed: %s", e)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
