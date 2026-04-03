"""
Debug Strava API access for one activity ID (from your DB or Strava URL).

  python -m runscope.scripts.strava_probe_activity 17942552845

Strava often returns 404 for activities your token cannot read (e.g. private
activities without activity:read_all), not only for wrong IDs. If the RunScope
UI shows the activity (local DB) but this script fails, re-authorize with
read,activity:read_all and refresh tokens.json.
"""

from __future__ import annotations

import argparse
import sys

from runscope.core.strava_auth import get_strava_client


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("activity_id", type=int)
    args = p.parse_args()
    aid = args.activity_id
    client = get_strava_client()

    try:
        a = client.get_activity(aid)
        print("get_activity: OK")
        print("  name:", getattr(a, "name", "?"))
        print("  private:", getattr(a, "private", "?"))
        print("  athlete id (resource):", getattr(getattr(a, "athlete", None), "id", "?"))
    except Exception as e:
        print("get_activity: FAILED —", e)
        print(
            "  Hint: 404 here often means missing scope activity:read_all for private "
            "activities, or wrong Strava account / deleted activity. Re-auth with "
            "read,activity:read_all if these are your private runs."
        )
        return 1

    try:
        streams = client.get_activity_streams(aid, types=["time", "heartrate", "distance"])
        t = streams.get("time")
        n = len(t.data) if t is not None and getattr(t, "data", None) else 0
        print("get_activity_streams: OK,", n, "points (time stream)")
    except Exception as e:
        print("get_activity_streams: FAILED —", e)
        print("  Hint: authorize the app with scope activity:read_all and update tokens.json.")
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
