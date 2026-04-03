"""RunScope configuration — see RunScope_Tech_Spec Section 9."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "runscope.db"
TOKEN_PATH = BASE_DIR / "tokens.json"


def _load_dotenv() -> None:
    try:
        from dotenv import load_dotenv

        load_dotenv(BASE_DIR / ".env")
    except ImportError:
        pass


_load_dotenv()

STRAVA_CLIENT_ID = os.environ.get("STRAVA_CLIENT_ID", "").strip()
STRAVA_CLIENT_SECRET = os.environ.get("STRAVA_CLIENT_SECRET", "").strip()
STRAVA_REDIRECT_URI = "http://localhost:8000/auth/callback"
STRAVA_SCOPES = "read,activity:read_all"

# Your Strava app may show a higher limit (e.g. 300/15 min). Default 100 is the public-doc baseline.
STRAVA_READ_LIMIT_PER_15MIN = int(os.environ.get("STRAVA_READ_LIMIT_PER_15MIN", "100"))

SUPPORTED_ACTIVITY_TYPES = {"Run", "TrailRun", "VirtualRun", "Treadmill"}

POLLING_INTERVAL_SEC = int(os.environ.get("POLLING_INTERVAL_SEC", "300"))

# Background Strava sync (APScheduler). Set STRAVA_SYNC_SCHEDULER_ENABLED=false to disable.
STRAVA_SYNC_SCHEDULER_ENABLED = os.environ.get("STRAVA_SYNC_SCHEDULER_ENABLED", "true").strip().lower() in (
    "1",
    "true",
    "yes",
)
# Minimum interval between scheduled sync jobs (seconds).
SCHEDULER_MIN_INTERVAL_SEC = int(os.environ.get("SCHEDULER_MIN_INTERVAL_SEC", "120"))

DEFAULT_HR_ZONES = {
    1: {"name": "Easy", "min": 0, "max": 126},
    2: {"name": "Aerobic", "min": 127, "max": 145},
    3: {"name": "Tempo", "min": 146, "max": 157},
    4: {"name": "Threshold", "min": 158, "max": 170},
    5: {"name": "VO2max", "min": 171, "max": 185},
}

MAX_HR = 185
MAX_HR_OBSERVED = 185
RESTING_HR = 52
LTHR = 165

RIEGEL_EXPONENT = 1.06
VDOT_STALE_WEEKS = 8

DEFAULT_SHOE_RETIREMENT_MILES = 500

CARDIAC_DRIFT_THRESHOLD_PCT = 5.0
PACE_VARIABILITY_THRESHOLD_CV = 0.20
CADENCE_DROP_THRESHOLD = 160
HR_OVERSHOOT_THRESHOLD_PCT = 0.30
RAMP_RATE_WARNING = 8.0

DEVICE_CUTOVER_DATE_ISO = "2025-12-25"
