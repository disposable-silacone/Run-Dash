"""Parse Garmin / Strava export .fit and .fit.gz files — Section 4.4.3."""

from __future__ import annotations

import gzip
import io
from pathlib import Path
from typing import Any, Optional

import pandas as pd
from fitparse import FitFile


def semicircles_to_degrees(semicircles: Optional[float]) -> Optional[float]:
    if semicircles is None:
        return None
    return float(semicircles) * (180.0 / 2**31)


def _field_dict(record) -> dict[str, Any]:
    return {f.name: f.value for f in record.fields}


def parse_fit_file(filepath: Path) -> pd.DataFrame:
    """Parse FIT into standardized stream rows (~1 Hz)."""
    path = Path(filepath)
    if path.suffix.lower() == ".gz" or (len(path.suffixes) >= 2 and path.suffixes[-1] == ".gz"):
        raw = gzip.open(path, "rb").read()
    else:
        raw = path.read_bytes()
    fitfile = FitFile(io.BytesIO(raw))

    records: list[dict] = []
    start_time = None

    for record in fitfile.get_messages("record"):
        data = _field_dict(record)
        ts = data.get("timestamp")
        if ts is None:
            continue
        if start_time is None:
            start_time = ts
        offset = (ts - start_time).total_seconds()

        lat = data.get("position_lat")
        lon = data.get("position_long")
        alt = data.get("enhanced_altitude")
        if alt is None:
            alt = data.get("altitude")
        spd = data.get("enhanced_speed")
        if spd is None:
            spd = data.get("speed")

        cad_raw = data.get("cadence")
        cad_spm = None
        if cad_raw is not None:
            cad_spm = int(float(cad_raw) * 2)

        records.append(
            {
                "time_offset_sec": int(offset),
                "latitude": semicircles_to_degrees(lat),
                "longitude": semicircles_to_degrees(lon),
                "altitude_m": float(alt) if alt is not None else None,
                "heartrate": int(data.get("heart_rate")) if data.get("heart_rate") is not None else None,
                "cadence": cad_spm,
                "speed_mps": float(spd) if spd is not None else None,
                "distance_m": float(data["distance"]) if data.get("distance") is not None else None,
                "temp_c": float(data["temperature"]) if data.get("temperature") is not None else None,
            }
        )

    df = pd.DataFrame(records)
    if df.empty:
        return df
    df = df.sort_values("time_offset_sec").reset_index(drop=True)
    return df
