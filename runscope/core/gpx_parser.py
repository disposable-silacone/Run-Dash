"""Parse Strava export .gpx / .gpx.gz — Section 4.4.4."""

from __future__ import annotations

import gzip
from pathlib import Path
from typing import Optional

import gpxpy
import pandas as pd


def _local_tag(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def _find_text_in_xml(elem, wanted: set[str]) -> Optional[str]:
    """Depth-first search for a node whose local tag is in wanted (e.g. hr, heartrate)."""
    stack = [elem]
    while stack:
        e = stack.pop()
        if e is None:
            continue
        tag = _local_tag(getattr(e, "tag", "") or "")
        if tag.lower() in wanted:
            txt = getattr(e, "text", None)
            if txt and str(txt).strip():
                return str(txt).strip()
        try:
            for c in list(e):
                stack.append(c)
        except TypeError:
            pass
    return None


def _extract_hr_from_point(point) -> Optional[str]:
    """Strava phone GPX often has no HR; Garmin / gpxtpx uses <gpxtpx:hr> under extensions."""
    if not getattr(point, "extensions", None):
        return None
    wanted = {"hr", "heartrate", "heartratebpm"}
    for ext in point.extensions:
        try:
            val = _find_text_in_xml(ext, wanted)
            if val:
                return val
        except Exception:
            continue
    return None


def _extract_extension(point, name: str) -> Optional[str]:
    if not getattr(point, "extensions", None):
        return None
    for ext in point.extensions:
        for child in ext:
            tag = _local_tag(child.tag)
            if tag.lower() == name.lower():
                t = child.text
                return t.strip() if t else None
    return None


def parse_gpx_file(filepath: Path) -> pd.DataFrame:
    path = Path(filepath)
    if path.suffix.lower() == ".gz" or (len(path.suffixes) >= 2 and path.suffixes[-1] == ".gz"):
        with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
            gpx = gpxpy.parse(f)
    else:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            gpx = gpxpy.parse(f)

    records: list[dict] = []
    start_time = None
    cumulative_distance = 0.0
    prev_point = None

    for track in gpx.tracks:
        for segment in track.segments:
            for point in segment.points:
                if point.time is None:
                    continue
                if start_time is None:
                    start_time = point.time
                offset = (point.time - start_time).total_seconds()

                if prev_point is not None:
                    d = point.distance_3d(prev_point)
                    cumulative_distance += float(d) if d is not None else 0.0

                hr_raw = _extract_hr_from_point(point) or _extract_extension(point, "hr") or _extract_extension(
                    point, "heartrate"
                )
                cad_raw = _extract_extension(point, "cadence")
                hr = int(float(hr_raw)) if hr_raw else None
                cad = int(float(cad_raw)) if cad_raw else None

                speed = 0.0
                if prev_point is not None and hasattr(point, "speed_between"):
                    try:
                        sb = point.speed_between(prev_point)
                        speed = float(sb) if sb is not None else 0.0
                    except Exception:
                        speed = 0.0

                records.append(
                    {
                        "time_offset_sec": int(offset),
                        "latitude": float(point.latitude) if point.latitude is not None else None,
                        "longitude": float(point.longitude) if point.longitude is not None else None,
                        "altitude_m": float(point.elevation) if point.elevation is not None else None,
                        "heartrate": hr,
                        "cadence": cad,
                        "speed_mps": speed,
                        "distance_m": cumulative_distance,
                        "temp_c": None,
                    }
                )
                prev_point = point

    df = pd.DataFrame(records)
    if df.empty:
        return df
    df = df.sort_values("time_offset_sec").reset_index(drop=True)
    return df
