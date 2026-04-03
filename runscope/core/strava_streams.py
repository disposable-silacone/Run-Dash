"""Convert Strava API stream payloads into the RunScope stream DataFrame schema."""

from __future__ import annotations

from typing import Any, Dict, Optional

import pandas as pd

# stravalib returns dict[str, Stream]; Stream has .data: Sequence
STREAM_TYPES = [
    "time",
    "latlng",
    "distance",
    "altitude",
    "heartrate",
    "cadence",
    "velocity_smooth",
    "grade_smooth",
    "moving",
    "temp",
]


def _len_streams(streams: Dict[str, Any]) -> int:
    for key in ("time", "distance", "heartrate"):
        s = streams.get(key)
        if s is not None and getattr(s, "data", None):
            return len(s.data)
    for s in streams.values():
        if s is not None and getattr(s, "data", None):
            return len(s.data)
    return 0


def strava_streams_to_dataframe(streams: Dict[str, Any]) -> pd.DataFrame:
    """
    Build one row per stream index. `time` stream is seconds from activity start.
    """
    n = _len_streams(streams)
    if n == 0:
        return pd.DataFrame()

    def col(name: str, i: int) -> Optional[Any]:
        st = streams.get(name)
        if st is None or not st.data or i >= len(st.data):
            return None
        return st.data[i]

    rows: list[dict] = []
    for i in range(n):
        ti = col("time", i)
        time_offset_sec = int(ti) if ti is not None else i
        lat = lon = None
        ll = col("latlng", i)
        if ll is not None and isinstance(ll, (list, tuple)) and len(ll) >= 2:
            lat, lon = float(ll[0]), float(ll[1])

        dist = col("distance", i)
        alt = col("altitude", i)
        hr = col("heartrate", i)
        cad = col("cadence", i)
        spd = col("velocity_smooth", i)
        gr = col("grade_smooth", i)
        mv = col("moving", i)
        tc = col("temp", i)

        rows.append(
            {
                "time_offset_sec": time_offset_sec,
                "latitude": lat,
                "longitude": lon,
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

    return pd.DataFrame(rows)
