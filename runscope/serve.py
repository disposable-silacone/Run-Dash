"""Run the app: python -m runscope.serve [PORT]

Default port 8000. If that port is busy (Windows 10048), pass another, e.g. 8001.
"""

from __future__ import annotations

import sys

import uvicorn


def main() -> None:
    port = 8000
    if len(sys.argv) > 1:
        port = int(sys.argv[1])
    uvicorn.run("runscope.main:app", host="127.0.0.1", port=port, reload=True)


if __name__ == "__main__":
    main()
