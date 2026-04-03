"""HR zones from user settings — Section 3.5 / 5.1."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional, Tuple

from sqlalchemy.orm import Session

from runscope import config
from runscope.db.database import get_setting


@dataclass
class ZoneDef:
    number: int
    name: str
    min_bpm: int
    max_bpm: int


def load_zones(session: Session) -> List[ZoneDef]:
    zones: List[ZoneDef] = []
    for n in range(1, 6):
        zmin = get_setting(session, f"hr_zone_{n}_min")
        zmax = get_setting(session, f"hr_zone_{n}_max")
        if zmin is None or zmax is None:
            d = config.DEFAULT_HR_ZONES[n]
            zones.append(ZoneDef(n, d["name"], d["min"], d["max"]))
        else:
            name = config.DEFAULT_HR_ZONES[n]["name"]
            zones.append(ZoneDef(n, name, int(zmin), int(zmax)))
    return zones


def zone_for_hr(hr: Optional[float], zones: List[ZoneDef]) -> Optional[int]:
    if hr is None:
        return None
    bpm = int(round(hr))
    for z in zones:
        if z.min_bpm <= bpm <= z.max_bpm:
            return z.number
    if bpm < zones[0].min_bpm:
        return 1
    return 5


def aggregate_time_in_zones(
    heartrates: List[Optional[int]], zones: List[ZoneDef], total_sec: int
) -> List[Tuple[int, str, int, int, int, float]]:
    """
    Returns list of (zone_number, zone_name, zmin, zmax, seconds, pct).
    """
    counts = {z.number: 0 for z in zones}
    with_hr = 0
    for hr in heartrates:
        if hr is None:
            continue
        with_hr += 1
        zn = zone_for_hr(float(hr), zones)
        if zn is not None:
            counts[zn] = counts.get(zn, 0) + 1

    denom = max(with_hr, 1)
    out: List[Tuple[int, str, int, int, int, float]] = []
    for z in zones:
        sec = counts.get(z.number, 0)
        pct = sec / denom
        out.append((z.number, z.name, z.min_bpm, z.max_bpm, sec, pct))
    return out
