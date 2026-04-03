"""Fetch logged-in athlete shoes from Strava and upsert into `gear`."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import httpx
from sqlalchemy.orm import Session

from runscope.core.strava_auth import ensure_fresh_tokens
from runscope.db.models import Gear

log = logging.getLogger(__name__)

STRAVA_SHOES_URL = "https://www.strava.com/api/v3/athlete/shoes"


def sync_shoes_from_strava(session: Session) -> int:
    """
    GET /athlete/shoes and merge into local gear rows (distance in meters from Strava).
    Returns number of shoes processed.
    """
    data = ensure_fresh_tokens()
    at = data.get("access_token")
    if not at:
        raise ValueError("Missing access_token in tokens.json")
    r = httpx.get(
        STRAVA_SHOES_URL,
        headers={"Authorization": f"Bearer {at}"},
        timeout=60.0,
    )
    r.raise_for_status()
    items = r.json()
    if not isinstance(items, list):
        log.warning("Unexpected athlete/shoes payload: %s", type(items))
        return 0

    now = datetime.now(UTC).isoformat()
    n = 0
    for s in items:
        if not isinstance(s, dict):
            continue
        gid = str(s.get("id") or "").strip()
        if not gid:
            continue
        name = (s.get("nickname") or s.get("name") or "Shoe").strip() or "Shoe"
        brand = s.get("brand_name")
        model = s.get("model_name")
        if isinstance(brand, str):
            brand = brand.strip() or None
        else:
            brand = None
        if isinstance(model, str):
            model = model.strip() or None
        else:
            model = None
        try:
            dist_m = float(s.get("distance") or 0)
        except (TypeError, ValueError):
            dist_m = 0.0
        retired = 1 if s.get("retired") else 0

        row = session.get(Gear, gid)
        if row is None:
            session.add(
                Gear(
                    id=gid,
                    name=name,
                    brand=brand,
                    model=model,
                    total_distance_m=dist_m,
                    retired=retired,
                    created_at=now,
                )
            )
        else:
            row.name = name
            row.brand = brand
            row.model = model
            row.total_distance_m = dist_m
            row.retired = retired
        n += 1

    session.commit()
    log.info("Synced %s shoes from Strava", n)
    return n
