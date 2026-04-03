"""
Print Strava rate-limit headers from a single GET /athlete call.

No separate "quota check" endpoint exists; usage is returned on normal API responses.

  python -m runscope.scripts.strava_limits
"""

from __future__ import annotations

import sys

import httpx

from runscope.core.strava_auth import ensure_fresh_tokens


def main() -> int:
    try:
        data = ensure_fresh_tokens()
        token = data["access_token"]
        r = httpx.get(
            "https://www.strava.com/api/v3/athlete",
            headers={"Authorization": f"Bearer {token}"},
            timeout=60.0,
        )
        print("HTTP", r.status_code)
        shown = False
        for k, v in sorted(r.headers.items()):
            lk = k.lower()
            if "rate" in lk or "limit" in lk:
                print(f"{k}: {v}")
                shown = True
        if not shown:
            print("(No X-RateLimit-* headers on this response — check docs or other endpoints.)")
            print("Response body prefix:", r.text[:200])
        return 0 if r.is_success else 1
    except Exception as e:
        print("Failed:", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
