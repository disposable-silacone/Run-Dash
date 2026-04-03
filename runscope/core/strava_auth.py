"""
Load Strava OAuth tokens from tokens.json, refresh when near expiry.

Put real secrets in runscope/tokens.json (gitignored) and/or set:
  STRAVA_CLIENT_ID, STRAVA_CLIENT_SECRET in runscope/.env

Tokens must be from the **same** Strava API application as client_id/client_secret
or refresh will fail.
"""

from __future__ import annotations

import json
import os
import time
from typing import Any, Optional

import httpx
from stravalib import Client

from runscope import config

_BUFFER_SEC = 600


def _try_load_dotenv() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv(config.BASE_DIR / ".env")
    except ImportError:
        pass


_try_load_dotenv()


def read_token_file() -> dict[str, Any]:
    p = config.TOKEN_PATH
    if not p.exists():
        raise FileNotFoundError(
            f"Missing {p}. Copy tokens.example.json to tokens.json and fill tokens "
            "(and optionally client_id / client_secret), or create the file by hand."
        )
    return json.loads(p.read_text(encoding="utf-8"))


def write_token_file(data: dict[str, Any]) -> None:
    out = {k: v for k, v in data.items() if not str(k).startswith("_") and k != "comment"}
    config.TOKEN_PATH.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")


def get_client_credentials() -> tuple[str, str]:
    raw: dict[str, Any] = {}
    if config.TOKEN_PATH.exists():
        raw = read_token_file()
    cid = (
        os.environ.get("STRAVA_CLIENT_ID", "").strip()
        or str(raw.get("client_id") or "").strip()
        or str(config.STRAVA_CLIENT_ID or "").strip()
    )
    csec = (
        os.environ.get("STRAVA_CLIENT_SECRET", "").strip()
        or str(raw.get("client_secret") or "").strip()
        or str(config.STRAVA_CLIENT_SECRET or "").strip()
    )
    if not cid or not csec:
        raise ValueError(
            "Strava client_id and client_secret are required for token refresh. "
            "Set STRAVA_CLIENT_ID and STRAVA_CLIENT_SECRET in runscope/.env, "
            "or add client_id / client_secret to tokens.json, "
            "or set STRAVA_CLIENT_ID / STRAVA_CLIENT_SECRET in config.py."
        )
    return cid, csec


def refresh_tokens(data: dict[str, Any]) -> dict[str, Any]:
    cid, csec = get_client_credentials()
    rt = data.get("refresh_token")
    if not rt:
        raise ValueError("tokens.json must include refresh_token to auto-refresh.")
    r = httpx.post(
        "https://www.strava.com/oauth/token",
        data={
            "client_id": cid,
            "client_secret": csec,
            "refresh_token": rt,
            "grant_type": "refresh_token",
        },
        timeout=60.0,
    )
    r.raise_for_status()
    new = r.json()
    data["access_token"] = new["access_token"]
    if new.get("refresh_token"):
        data["refresh_token"] = new["refresh_token"]
    if new.get("expires_at") is not None:
        data["expires_at"] = int(new["expires_at"])
    # Strava sometimes includes granted scopes (space-separated) on token exchange / refresh.
    if new.get("scope") is not None:
        data["scope"] = new["scope"]
    return data


def ensure_fresh_tokens(data: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    data = dict(data or read_token_file())
    now = int(time.time())
    exp = data.get("expires_at")
    if exp is None:
        return data
    if not isinstance(exp, (int, float)):
        return data
    if int(exp) - now >= _BUFFER_SEC:
        return data
    if not data.get("refresh_token"):
        return data
    data = refresh_tokens(data)
    write_token_file(data)
    return data


def get_strava_client() -> Client:
    """stravalib Client with a valid access_token (refreshed if needed)."""
    data = ensure_fresh_tokens()
    at = data.get("access_token")
    if not at:
        raise ValueError("tokens.json must include access_token.")
    exp = data.get("expires_at")
    rt = data.get("refresh_token")
    kw: dict[str, Any] = {"access_token": at, "refresh_token": rt}
    if exp is not None:
        kw["token_expires"] = int(exp)
    return Client(**kw)
