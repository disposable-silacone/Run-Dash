"""
Show which OAuth scopes Strava associated with your tokens.

  python -m runscope.scripts.strava_show_scopes

Uses the optional "scope" field in tokens.json if present (filled on refresh
when Strava returns it). To force a refresh and try to capture scope:

  python -m runscope.scripts.strava_show_scopes --refresh

If scope is still missing, rely on the authorize redirect (?scope=...) or the
JSON from POST /oauth/token when you exchange the authorization code.
"""

from __future__ import annotations

import argparse
import sys

from runscope.core.strava_auth import read_token_file, refresh_tokens, write_token_file


def main() -> int:
    p = argparse.ArgumentParser(description="Print Strava OAuth scopes for tokens.json")
    p.add_argument(
        "--refresh",
        action="store_true",
        help="POST to oauth/token with grant_type=refresh_token (updates tokens.json)",
    )
    args = p.parse_args()

    data = read_token_file()
    sc = data.get("scope")
    if sc:
        print("scopes (tokens.json):", sc)
    else:
        print('No "scope" key in tokens.json yet (Strava may omit it on some responses).')

    if args.refresh:
        data = refresh_tokens(dict(data))
        write_token_file(data)
        sc2 = data.get("scope")
        if sc2:
            print("scopes (after refresh):", sc2)
        else:
            print(
                "Refresh response had no scope field. Re-authorize with "
                "approval_prompt=force&scope=read,activity:read_all and save "
                "the scope from the token exchange JSON or the redirect URL."
            )

    if not sc and not args.refresh:
        print('Tip: run with --refresh to try to capture scope on the next refresh.')

    return 0


if __name__ == "__main__":
    sys.exit(main())
