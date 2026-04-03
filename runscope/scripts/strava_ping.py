"""Verify Strava tokens: python -m runscope.scripts.strava_ping"""

from __future__ import annotations

import sys

from runscope.core.strava_auth import get_strava_client


def main() -> int:
    try:
        client = get_strava_client()
        athlete = client.get_athlete()
        print("OK — authenticated as:", getattr(athlete, "firstname", "?"), getattr(athlete, "lastname", ""))
        print("Athlete id:", getattr(athlete, "id", "?"))
        return 0
    except Exception as e:
        print("Failed:", e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
