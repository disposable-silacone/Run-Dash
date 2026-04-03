"""
Delete all imported activities (and cascaded streams/splits/zones), then import again.

Use after fixing parsers/splits so historical rows pick up the new logic:

  set PYTHONPATH=.
  python -m runscope.scripts.reimport_strava_export "C:\\path\\to\\Strava-Export"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from sqlalchemy import select

from runscope.db.database import SessionLocal, init_db
from runscope.db.models import Activity
from runscope.scripts.import_strava_export import import_export


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Wipe activities and re-import Strava export.")
    p.add_argument("export_dir", type=Path, help="Unzipped Strava export folder")
    args = p.parse_args(argv)
    export_dir = args.export_dir.resolve()
    if not export_dir.is_dir():
        print("Not a directory:", export_dir, file=sys.stderr)
        return 1

    init_db()
    with SessionLocal() as session:
        rows = list(session.scalars(select(Activity)).all())
        n = len(rows)
        for a in rows:
            session.delete(a)
        session.commit()
        print(f"Removed {n} activities.")
        import_export(export_dir, session)
    return 0


if __name__ == "__main__":
    sys.exit(main())
