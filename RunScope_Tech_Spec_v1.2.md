# RunScope — Running Dashboard & Prediction System

## Technical Specification v1.2

**Author:** Dan
**Date:** April 3, 2026
**Status:** Draft v1.2 — Strava bulk + API streams + Garmin FIT backfill (revised)

**Changelog (v1.1 → v1.2):**

- Documents **verified** limits of Strava’s **bulk account export** for per-second HR vs the **Strava Streams API**.
- Adds **Garmin Connect data export** as the **preferred offline source** for historically accurate HR/cadence (native `.fit` records).
- Reconciles **implementation phases** with the above (OAuth + API backfill or Garmin FIT merge, not “GPX-only export”).
- Adds **§1.4** (verification + recommended next steps before build) and **§4.4.0** (external verification summary).

---

## 1. Project Overview

### 1.1 Goal

Build a local-only dashboard that automatically ingests running data from Strava, provides Garmin Connect-level activity detail, tracks training load and fitness over time, and predicts race times for 5K through marathon distances.

### 1.2 Core Capabilities

- **Automatic sync** of new Strava activities (polling-based, local cron)
- **Per-second granularity** for HR, pace, cadence, elevation, GPS (via Strava Streams API)
- **Activity deep-dive** comparable to Garmin Connect (splits, HR zones, elevation profile, pace chart, cadence analysis)
- **Race time predictions** using VDOT, Riegel, and McMillan-style formulas with auto-detected quality efforts (user-confirmed)
- **Training load modeling** via TSS and the Banister impulse-response model (fitness/fatigue/form)
- **HR zone distribution** per activity and over rolling time windows
- **Shoe mileage tracking** with retirement warnings
- **Post-run analysis** — rule-based engine that flags cardiac drift, pacing issues, cadence anomalies, and other noteworthy patterns

### 1.3 What This Is NOT (Phase 1)

- Not cloud-hosted — runs entirely on local machine
- No mobile app — browser-based dashboard at `localhost`
- No email reports yet (future phase)
- No LLM dependency for core analysis — pure Python rule engine; Claude API is a future optional add-on for narrative summaries

### 1.4 Data pipeline — verification & recommended next steps (read before coding)

This section records **externally verified** facts and a **sequenced plan**. It is intentionally ahead of deep implementation work.

#### Verified: Strava bulk export vs Streams API

| Source | Per-second HR / rich sensor streams? | Notes |
|--------|--------------------------------------|--------|
| **Strava bulk export** (`activities/*.gpx`) | **Usually no** for phone-era and many re-encoded activities | Strava commonly ships **GPX without `<hr>` / TrackPointExtension** even when the original upload (e.g. Garmin FIT) contained HR. `activities.csv` carries **summary** fields (e.g. average HR) when available, not second-by-second data. *Empirically confirmed on Dan’s 2026 export.* |
| **Strava Streams API** (`GET /activities/{id}/streams`) | **Yes, when Strava stores the stream** | Official API exposes stream types including **`heartrate`** (BPM per tick), aligned in index with `time`, `distance`, `altitude`, `latlng`, etc. Requires scope **`activity:read_all`**. See [Strava Streams reference](https://developers.strava.com/docs/reference/#api-Streams-getActivityStreams) and [Streams overview](https://strava.github.io/api/v3/streams/). |
| **Garmin Connect export** (ZIP of **`.fit`**) | **Yes** | Device-native records retain HR, cadence, power (if any), barometric altitude, laps — **source of truth** independent of Strava’s GPX conversion. |

**Caveats (API):** A stream may be **missing or shorter** if the activity was recorded without a sensor, privacy settings block it, or Strava never ingested that stream. Always handle empty `heartrate` arrays gracefully.

#### Recommended next steps (before changing application code)

1. **Receive Garmin export** — Download from [Garmin account data management](https://www.garmin.com/account/datamanagement/) (or equivalent). Unzip and confirm **`.fit`** files for runs of interest.
2. **Register Strava API app** — Create an application in Strava settings; note **Client ID**, **Client Secret**, set redirect URI to `http://localhost:8000/auth/callback` (or chosen port).
3. **Decide backfill strategy** (pick one or combine):
   - **A. API-first:** OAuth once, then batch-fetch streams for each Strava activity ID from `activities.csv` (rate-limited; resumable). Best when Strava already holds HR streams for those activities.
   - **B. Garmin-first:** Parse FIT files for HR-rich streams; **merge** into existing DB rows by matching **start time (UTC/local) ± tolerance** and **distance** (or duration), since Garmin files do not use Strava activity IDs.
   - **C. Hybrid:** Use FIT when available for an activity; otherwise fall back to Strava API streams; otherwise GPX/summary only.
4. **Implement OAuth + token storage** (`tokens.json`) if not already done — **prerequisite** for API backfill and ongoing sync.
5. **Implement resumable stream fetcher** — Respect **100 requests / 15 min** and **1000 / day**; persist progress (e.g. last successful activity id) so imports can restart.
6. **Re-run pipeline** — After backfill, recompute splits, HR zones, TSS, and analysis for affected activities via existing `stream_processor` / training load modules.

*No code changes are strictly required to adopt this spec; it guides the next development iteration.*

---

## 2. Architecture

### 2.1 Stack

| Layer | Technology | Notes |
|-------|-----------|-------|
| Backend | **FastAPI** (Python 3.11+) | REST API + serves frontend |
| Database | **SQLite** | Single file, no server, portable |
| Frontend | **HTML / CSS / JavaScript** | Vanilla JS + Chart.js (time series) + Leaflet (maps) |
| Strava Integration | **stravalib** | Python Strava API wrapper |
| FIT Parsing | **fitparse** | Primary: parse Garmin .fit files from Strava export + future syncs |
| GPX Parsing | **gpxpy** | Primary: parse phone-era .gpx files from Strava export |
| Data Processing | **pandas**, **numpy** | Stream processing, rolling calculations |
| Task Scheduling | **APScheduler** | In-process polling scheduler |
| Charts | **Chart.js** | Lightweight, extensible, good time-series support |
| Maps | **Leaflet.js** + **OpenStreetMap** | GPS route rendering |

### 2.2 Project Structure

```
runscope/
├── main.py                     # FastAPI app entry point
├── config.py                   # Settings, Strava credentials, HR zones, thresholds
├── requirements.txt
├── runscope.db                 # SQLite database (gitignored)
├── tokens.json                 # Strava OAuth tokens (gitignored)
│
├── api/
│   ├── routes_activities.py    # Activity CRUD + sync endpoints
│   ├── routes_dashboard.py     # Dashboard data endpoints
│   ├── routes_predictions.py   # Race prediction endpoints
│   ├── routes_gear.py          # Shoe tracking endpoints
│   └── routes_settings.py      # User config (HR zones, thresholds)
│
├── core/
│   ├── strava_client.py        # Strava API wrapper (auth, fetch, streams)
│   ├── sync.py                 # Polling logic, new activity detection
│   ├── fit_parser.py           # FIT file → DataFrame parser
│   ├── gpx_parser.py           # GPX file → DataFrame parser
│   ├── stream_processor.py     # Raw stream → structured data pipeline
│   ├── analysis_engine.py      # Post-run analysis (drift, pacing, anomalies)
│   ├── prediction_engine.py    # VDOT, Riegel, McMillan race predictions
│   ├── training_load.py        # TSS, CTL, ATL, TSB (Banister model)
│   └── zone_calculator.py      # HR zone computation and classification
│
├── db/
│   ├── models.py               # SQLAlchemy ORM models
│   ├── schema.sql              # Raw SQL schema (reference)
│   └── migrations/             # Schema versioning (alembic or manual)
│
├── static/
│   ├── index.html              # Dashboard SPA shell
│   ├── css/
│   │   └── styles.css
│   └── js/
│       ├── app.js              # Router, state management
│       ├── dashboard.js        # Main dashboard view
│       ├── activity_detail.js  # Single activity deep-dive
│       ├── predictions.js      # Race prediction view
│       ├── training_load.js    # Fitness/fatigue chart view
│       ├── gear.js             # Shoe tracking view
│       └── charts.js           # Chart.js helpers and configs
│
└── scripts/
    ├── import_strava_export.py   # Strava ZIP: CSV index + API stream backfill + GPX fallback
    ├── import_garmin_fit_overlay.py # Garmin export: merge FIT into matched Strava activities
    ├── reimport_strava_export.py   # Wipe activities + full re-import (dev / parser upgrades)
    ├── recalculate_tss.py      # Rebuild training load from scratch
    └── export_data.py          # CSV export utility
```

### 2.3 System Flow

```
┌──────────────┐     poll every 5 min      ┌──────────────────┐
│  APScheduler  │ ─────────────────────────▶ │  Strava API      │
│  (or manual)  │                            │  /activities      │
└──────┬───────┘                            │  /streams         │
       │                                     └────────┬─────────┘
       │ new activity detected                        │ JSON response
       ▼                                              ▼
┌──────────────┐                            ┌──────────────────┐
│  sync.py      │ ◀──────────────────────── │  strava_client.py │
│  orchestrator │                            └──────────────────┘
└──────┬───────┘
       │
       ├──▶ stream_processor.py  → parse streams, compute splits, zones
       ├──▶ training_load.py     → compute TSS, update CTL/ATL/TSB
       ├──▶ analysis_engine.py   → flag drift, pacing, anomalies
       ├──▶ prediction_engine.py → if quality effort, update predictions
       │
       ▼
┌──────────────┐                            ┌──────────────────┐
│  SQLite DB    │ ◀──────── ORM ──────────▶ │  FastAPI routes   │
│  runscope.db  │                            │  /api/*           │
└──────────────┘                            └────────┬─────────┘
                                                      │ JSON
                                                      ▼
                                             ┌──────────────────┐
                                             │  Browser UI       │
                                             │  localhost:8000   │
                                             └──────────────────┘
```

---

## 3. Data Model (SQLite)

### 3.1 Core Tables

#### `activities`
The summary record for each run. One row per Strava activity.

```sql
CREATE TABLE activities (
    id                  INTEGER PRIMARY KEY,    -- Strava activity ID
    name                TEXT NOT NULL,
    description         TEXT,
    activity_type       TEXT NOT NULL,           -- 'Run', 'TrailRun', 'Treadmill', etc.
    start_date          TEXT NOT NULL,           -- ISO 8601 UTC
    start_date_local    TEXT NOT NULL,           -- ISO 8601 local time
    timezone            TEXT,
    elapsed_time_sec    INTEGER NOT NULL,
    moving_time_sec     INTEGER NOT NULL,
    distance_m          REAL NOT NULL,           -- meters
    total_elevation_m   REAL,                    -- meters gained
    avg_speed_mps       REAL,                    -- m/s
    max_speed_mps       REAL,
    avg_heartrate       REAL,
    max_heartrate       INTEGER,
    avg_cadence         REAL,                    -- steps per minute (full, not half)
    calories            INTEGER,
    suffer_score        INTEGER,                 -- Strava's relative effort
    avg_temp_c          REAL,
    weather_summary     TEXT,                    -- optional: fetched or manual
    gear_id             TEXT,                    -- FK → gear.id (Strava gear ID)
    strava_map_polyline TEXT,                    -- encoded polyline for route
    has_streams         INTEGER DEFAULT 0,       -- 1 if second-by-second data stored
    is_quality_effort   INTEGER DEFAULT 0,       -- 0=no, 1=auto-suggested, 2=user-confirmed
    quality_effort_type TEXT,                    -- 'race', 'tempo', 'threshold', 'interval'
    tss                 REAL,                    -- training stress score
    device_source       TEXT,                    -- 'phone_strava', 'garmin_watch', 'unknown'
    data_quality        TEXT DEFAULT 'full',     -- 'full' (Garmin), 'limited' (phone), 'minimal' (treadmill)
    import_source       TEXT,                    -- 'strava_api', 'fit_file', 'gpx_file', 'strava_export'
    notes               TEXT,                    -- user notes
    created_at          TEXT DEFAULT (datetime('now')),
    updated_at          TEXT DEFAULT (datetime('now'))
);
```

#### `activity_streams`
Second-by-second data. This is the high-resolution data from Strava's Streams API.

```sql
CREATE TABLE activity_streams (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id     INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    time_offset_sec INTEGER NOT NULL,           -- seconds from activity start
    latitude        REAL,
    longitude       REAL,
    altitude_m      REAL,
    heartrate       INTEGER,
    cadence         INTEGER,                    -- steps/min (full stride)
    speed_mps       REAL,                       -- m/s (instantaneous)
    distance_m      REAL,                       -- cumulative distance
    grade_pct       REAL,                       -- gradient percentage
    temp_c          REAL,
    moving          INTEGER                     -- 1 if moving, 0 if stopped
);

CREATE INDEX idx_streams_activity ON activity_streams(activity_id);
CREATE INDEX idx_streams_time ON activity_streams(activity_id, time_offset_sec);
```

#### `activity_splits`
Per-mile (or per-km) splits, computed from streams.

```sql
CREATE TABLE activity_splits (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id     INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    split_number    INTEGER NOT NULL,           -- 1-indexed
    split_unit      TEXT NOT NULL DEFAULT 'mile', -- 'mile' or 'km'
    distance_m      REAL NOT NULL,
    elapsed_time_sec INTEGER NOT NULL,
    moving_time_sec INTEGER NOT NULL,
    avg_speed_mps   REAL,
    avg_heartrate   REAL,
    max_heartrate   INTEGER,
    avg_cadence     REAL,
    elevation_gain_m REAL,
    elevation_loss_m REAL,
    avg_grade_pct   REAL
);

CREATE INDEX idx_splits_activity ON activity_splits(activity_id);
```

#### `activity_laps`
Garmin/Strava lap data (auto-lap or manual lap press).

```sql
CREATE TABLE activity_laps (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id     INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    lap_index       INTEGER NOT NULL,
    start_index     INTEGER,                    -- stream index
    end_index       INTEGER,
    elapsed_time_sec INTEGER NOT NULL,
    moving_time_sec INTEGER NOT NULL,
    distance_m      REAL NOT NULL,
    avg_speed_mps   REAL,
    max_speed_mps   REAL,
    avg_heartrate   REAL,
    max_heartrate   INTEGER,
    avg_cadence     REAL,
    total_elevation_m REAL,
    lap_trigger     TEXT                        -- 'distance', 'manual', 'time'
);
```

#### `hr_zone_distribution`
Per-activity time-in-zone breakdown.

```sql
CREATE TABLE hr_zone_distribution (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id     INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    zone_number     INTEGER NOT NULL,           -- 1-5
    zone_name       TEXT NOT NULL,              -- 'Easy', 'Aerobic', 'Tempo', 'Threshold', 'VO2max'
    zone_min_bpm    INTEGER NOT NULL,
    zone_max_bpm    INTEGER NOT NULL,
    time_in_zone_sec INTEGER NOT NULL,
    pct_of_total    REAL NOT NULL               -- 0.0 to 1.0
);

CREATE INDEX idx_zones_activity ON hr_zone_distribution(activity_id);
```

### 3.2 Training Load Tables

#### `daily_training_load`
One row per day. Tracks the Banister impulse-response model.

```sql
CREATE TABLE daily_training_load (
    date            TEXT PRIMARY KEY,           -- YYYY-MM-DD
    daily_tss       REAL DEFAULT 0,             -- sum of TSS for all activities that day
    ctl             REAL,                       -- Chronic Training Load (fitness), 42-day EMA
    atl             REAL,                       -- Acute Training Load (fatigue), 7-day EMA
    tsb             REAL,                       -- Training Stress Balance (form = CTL - ATL)
    ramp_rate       REAL,                       -- week-over-week CTL change
    activity_count  INTEGER DEFAULT 0
);
```

### 3.3 Prediction Tables

#### `quality_efforts`
Activities flagged as meaningful efforts for prediction. Auto-detected, user-confirmed.

```sql
CREATE TABLE quality_efforts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id     INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    effort_type     TEXT NOT NULL,              -- 'race', 'tempo', 'threshold', 'time_trial'
    distance_m      REAL NOT NULL,              -- effective distance of the effort
    time_sec        INTEGER NOT NULL,           -- time for that distance
    pace_per_mile   REAL NOT NULL,              -- seconds per mile
    vdot            REAL,                       -- computed VDOT from this effort
    auto_detected   INTEGER DEFAULT 1,          -- 1=auto, 0=manual
    user_confirmed  INTEGER DEFAULT 0,          -- 1=confirmed by user
    detection_reason TEXT,                      -- why the system flagged it
    created_at      TEXT DEFAULT (datetime('now'))
);
```

#### `race_predictions`
Cached predictions, updated whenever a new quality effort is confirmed.

```sql
CREATE TABLE race_predictions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    computed_date   TEXT NOT NULL,              -- when this prediction was generated
    source_effort_id INTEGER REFERENCES quality_efforts(id),
    method          TEXT NOT NULL,              -- 'vdot', 'riegel', 'mcmillan'
    vdot_value      REAL,
    pred_5k_sec     INTEGER,
    pred_10k_sec    INTEGER,
    pred_10mi_sec   INTEGER,
    pred_half_sec   INTEGER,
    pred_marathon_sec INTEGER,
    confidence      TEXT                        -- 'high', 'medium', 'low' based on data freshness
);
```

### 3.4 Gear Table

#### `gear`

```sql
CREATE TABLE gear (
    id              TEXT PRIMARY KEY,           -- Strava gear ID (e.g., 'g12345')
    name            TEXT NOT NULL,
    brand           TEXT,
    model           TEXT,
    total_distance_m REAL DEFAULT 0,            -- lifetime mileage
    retired         INTEGER DEFAULT 0,
    retirement_distance_m REAL DEFAULT 804672,  -- default 500 miles in meters
    notes           TEXT,
    created_at      TEXT DEFAULT (datetime('now'))
);
```

### 3.5 User Settings

#### `user_settings`
Key-value store for configuration.

```sql
CREATE TABLE user_settings (
    key             TEXT PRIMARY KEY,
    value           TEXT NOT NULL,
    updated_at      TEXT DEFAULT (datetime('now'))
);

-- Default values to insert on first run:
-- max_hr              → '185'       (observed during all-out 5K PR)
-- max_hr_observed     → '185'       (auto-updates if exceeded)
-- resting_hr          → '52'        (from Garmin Connect)
-- lthr                → '165'       (estimated ~89% max; auto-refines)
-- hr_zone_method      → 'custom'    (vs 'percentage' or 'karvonen')
-- hr_zone_1_min       → '0'
-- hr_zone_1_max       → '126'
-- hr_zone_2_min       → '127'
-- hr_zone_2_max       → '145'
-- hr_zone_3_min       → '146'
-- hr_zone_3_max       → '157'
-- hr_zone_4_min       → '158'
-- hr_zone_4_max       → '170'
-- hr_zone_5_min       → '171'
-- hr_zone_5_max       → '185'
-- preferred_units     → 'imperial'
-- split_unit          → 'mile'
-- shoe_retire_miles   → '500'
-- polling_interval    → '300'       (seconds, 5 minutes)
-- strava_client_id    → ''
-- strava_client_secret → ''
-- device_cutover_date → '2025-12-25'  (phone→Garmin watch transition)
```

---

## 4. Strava Integration

### 4.1 Authentication (OAuth 2.0)

Strava uses OAuth 2.0 with refresh tokens. The flow:

1. **First-time setup:** User visits `localhost:8000/auth/strava` → redirected to Strava authorization page → grants read access → Strava redirects back with auth code → app exchanges for access + refresh tokens → stored in `tokens.json`
2. **Ongoing:** Access tokens expire every 6 hours. The `strava_client.py` auto-refreshes using the stored refresh token before any API call.

**Required Strava API scopes:** `read,activity:read_all`

**Rate limits:** 100 requests per 15 minutes, 1000 per day. The polling approach will use ~3 requests per sync (list activities, get activity detail, get streams), so well within limits.

### 4.2 Polling Strategy (No Webhook Needed)

Since this is local-only, we use APScheduler to poll:

```python
# Pseudocode — sync.py
async def check_for_new_activities():
    """Runs every 5 minutes via APScheduler."""
    latest_local = db.get_most_recent_activity_timestamp()
    new_activities = strava.get_activities(after=latest_local)

    for activity in new_activities:
        if activity.type not in SUPPORTED_TYPES:  # Run, TrailRun, VirtualRun
            continue

        # Fetch full detail + streams
        detail = strava.get_activity(activity.id)
        streams = strava.get_activity_streams(
            activity.id,
            types=['time', 'latlng', 'distance', 'altitude',
                   'heartrate', 'cadence', 'velocity_smooth',
                   'grade_smooth', 'moving', 'temp']
        )

        # Process and store
        process_and_store(detail, streams)
```

### 4.3 Manual Sync

Dashboard includes a "Sync Now" button that triggers the same logic on demand, bypassing the scheduler interval.

### 4.4 Historical Backfill — Hybrid Import Strategy

#### 4.4.0 External verification summary

- **Strava Streams API** exposes **`heartrate`** (and other types) as aligned arrays; **`activity:read_all`** is required for full access. This is the correct way to obtain **per-second HR** for activities stored on Strava when building from a bulk export index. Reference: [developers.strava.com — Streams](https://developers.strava.com/docs/reference/#api-Streams-getActivityStreams).
- **Strava bulk ZIP** is still valuable for **`activities.csv`** (stable **Strava activity IDs**, names, dates, gear, summary stats) and for **offline GPX** when the API is unavailable — but **must not** be assumed to contain per-point HR.
- **Garmin bulk export FIT** is the **best offline option** for **historically accurate** HR/cadence/altitude when Strava’s GPX is stripped or when API backfill is impractical.

#### The Problem with Strava's Bulk Export (GPX)

Strava’s account archive often stores activities as **GPX** under `activities/`. In practice, many files contain **only** trackpoints with **lat/lon/ele/time** — **no** per-point heart rate — even when the same activity on Strava’s servers has HR (because GPX is a lossy export format for this purpose). The `activities.csv` file provides **summary** metrics (e.g. average HR) when Strava has them; it does **not** replace second-by-second streams.

#### The Solution: Three-layer strategy

1. **Index layer (offline):** Parse Strava **`activities.csv`** for authoritative **activity IDs**, metadata, and gear — no API quota consumed.
2. **Stream layer (online, Strava):** For each ID, call **Streams API** with types `time,latlng,distance,altitude,heartrate,cadence,...` to populate `activity_streams` when data exists on Strava.
3. **Device layer (offline, Garmin):** Parse **Garmin `.fit`** from a **Garmin Connect data export** for **native** HR/cadence/laps; **merge** into RunScope by matching **start timestamp + distance/duration** (Garmin files do not embed Strava IDs). Use when v1 quality matters for hill/HR analysis or when API limits block a full backfill.
4. **Fallback:** Local **GPX/FIT** from the Strava ZIP if present; else summary-only row.

**Priority order (recommended default):** Garmin FIT (if matched) → Strava API streams → Strava export GPX → CSV summary only.

#### 4.4.1 Strava Export Structure

The bulk export zip contains:

```
export_xxxxx/
├── activities.csv              ← Master index: activity ID, name, type, date, gear, etc.
├── activities/
│   ├── 1234567890.gpx          ← GPX file (may lack HR/cadence even for Garmin activities)
│   ├── 1234567890.gpx.gz       ← Gzipped GPX
│   ├── 1234567891.fit          ← Rare: some exports include original FIT files
│   ├── 1234567891.fit.gz       ← Gzipped FIT
│   └── ...                     ← Files may be in subdirectories
├── profile.csv
├── gear.csv                    ← Shoe/gear data with Strava gear IDs
└── ...
```

**Important:** The filenames in the `activities/` directory correspond to Strava activity IDs, which are the same IDs used by the Strava API. This is the key link between the bulk export and the API.

**Note:** Some exports ship **`shoes.csv`** instead of or in addition to **`gear.csv`**; the importer should accept either.

#### 4.4.1a Garmin Connect personal data export (FIT)

A **Garmin Connect “Download your data”** archive is independent of Strava. Layout varies, but running activities appear as **`.fit`** files (often many files in a flat folder or dated subfolders). Filenames **do not** match Strava activity IDs.

**Merge strategy (required for RunScope):** For each candidate `.fit`, derive **`start_time` (UTC)**, **distance**, and **elapsed/moving time** from the file header / records. Match to an existing `activities` row (ingested from Strava) when:

- `|start_strava − start_fit| ≤ 120` seconds (tunable), and  
- `|distance_strava − distance_fit| / max(distance, 1) ≤ 0.02` (2% tolerance), and  
- Same **local calendar day** as a sanity check.

If **zero or multiple** matches, **skip** and log (optional future: manual link UI). On success, **replace** `activity_streams` (and recompute splits/zones/TSS) from FIT — Garmin is higher priority than Strava GPX per §4.4 priority order.

#### 4.4.2 Import Script (`scripts/import_strava_export.py`)

```python
# Pseudocode — import_strava_export.py

import time
from pathlib import Path

# Rate limit: 100 requests per 15 minutes, 1000 per day
# Each activity needs 2 API calls (detail + streams) = ~50 activities per 15-min window
RATE_LIMIT_BATCH = 45           # conservative: 45 activities per batch
RATE_LIMIT_COOLDOWN_SEC = 960   # 16 minutes between batches


def import_export(export_path: Path, strava_client):
    """
    Main entry point. Accepts path to unzipped Strava export directory
    and an authenticated Strava API client.

    Phase 1: Import metadata from activities.csv (instant, no API needed)
    Phase 2: Enrich with API streams (rate-limited, resumable)
    """

    # === PHASE 1: METADATA FROM BULK EXPORT ===

    # Step 1: Parse activities.csv for metadata
    activities_df = pd.read_csv(export_path / "activities.csv")
    activities_df = activities_df[
        activities_df['Activity Type'].isin(SUPPORTED_ACTIVITY_TYPES)
    ]
    log.info(f"Found {len(activities_df)} running activities in export")

    # Step 2: Parse gear.csv and upsert into gear table
    if (export_path / "gear.csv").exists():
        import_gear(export_path / "gear.csv")

    # Step 3: Create skeleton activity records from CSV metadata
    for _, row in activities_df.iterrows():
        activity_id = row['Activity ID']
        if db.activity_exists(activity_id):
            continue

        activity_date = parse_date(row['Activity Date'])
        device_source = classify_device(activity_date)

        db.insert_activity_skeleton(
            id=activity_id,
            name=row.get('Activity Name', ''),
            activity_type=row['Activity Type'],
            start_date=row['Activity Date'],
            distance_m=row.get('Distance') or 0,          # meters
            elapsed_time_sec=row.get('Elapsed Time') or 0,
            moving_time_sec=row.get('Moving Time') or 0,
            elevation_m=row.get('Elevation Gain') or 0,
            gear_id=row.get('Gear') or None,
            device_source=device_source,
            has_streams=0,       # Will be set to 1 after API enrichment
            import_source='strava_export_csv'
        )

    log.info("Phase 1 complete: all activity skeletons imported from CSV")

    # === PHASE 2: ENRICH WITH STRAVA API STREAMS ===

    activities_needing_streams = db.get_activities_without_streams()
    total = len(activities_needing_streams)
    log.info(f"Phase 2: {total} activities need stream data from API")

    batch_count = 0
    for i, activity in enumerate(activities_needing_streams):
        activity_id = activity.id

        try:
            # Fetch full activity detail (avg HR, max HR, calories, etc.)
            detail = strava_client.get_activity(activity_id)

            # Fetch per-second streams
            streams = strava_client.get_activity_streams(
                activity_id,
                types=['time', 'latlng', 'distance', 'altitude',
                       'heartrate', 'cadence', 'velocity_smooth',
                       'grade_smooth', 'moving', 'temp'],
                resolution='high'  # up to 10,000 points; use 'all' if needed
            )

            # Convert API streams to DataFrame
            streams_df = api_streams_to_dataframe(streams)

            # Assess data quality based on what streams were returned
            data_quality = assess_data_quality(streams_df, activity.device_source)

            # Update activity record with full detail
            db.update_activity_from_detail(activity_id, detail, data_quality,
                                           import_source='strava_api')

            # Process and store streams (splits, zones, TSS)
            process_and_store_streams(activity_id, streams_df)

            log.info(f"[{i+1}/{total}] Enriched activity {activity_id} "
                     f"({data_quality} quality)")

        except RateLimitError:
            log.warning(f"Rate limited at activity {i+1}/{total}. "
                        f"Cooling down {RATE_LIMIT_COOLDOWN_SEC}s...")
            time.sleep(RATE_LIMIT_COOLDOWN_SEC)
            continue  # Retry on next pass

        except ActivityNotFoundError:
            log.warning(f"Activity {activity_id} not found via API. "
                        f"Falling back to local file...")
            fallback_to_local_file(export_path, activity_id)

        except Exception as e:
            log.error(f"Error enriching {activity_id}: {e}. Skipping.")
            continue

        # Rate limiting: pause between batches
        batch_count += 1
        if batch_count >= RATE_LIMIT_BATCH:
            log.info(f"Batch of {RATE_LIMIT_BATCH} complete. "
                     f"Cooling down {RATE_LIMIT_COOLDOWN_SEC}s...")
            time.sleep(RATE_LIMIT_COOLDOWN_SEC)
            batch_count = 0

    # === PHASE 3: COMPUTE TRAINING LOAD ===
    recalculate_all_training_load()
    log.info("Import complete.")


def api_streams_to_dataframe(streams) -> pd.DataFrame:
    """
    Convert Strava API stream response to a standardized DataFrame.
    Strava returns streams as parallel arrays keyed by type.
    """
    data = {}
    if 'time' in streams:
        data['time_offset_sec'] = streams['time'].data
    if 'latlng' in streams:
        latlngs = streams['latlng'].data
        data['latitude'] = [ll[0] for ll in latlngs]
        data['longitude'] = [ll[1] for ll in latlngs]
    if 'distance' in streams:
        data['distance_m'] = streams['distance'].data
    if 'altitude' in streams:
        data['altitude_m'] = streams['altitude'].data
    if 'heartrate' in streams:
        data['heartrate'] = streams['heartrate'].data
    if 'cadence' in streams:
        # Strava API returns running cadence as steps per minute (full stride)
        data['cadence'] = streams['cadence'].data
    if 'velocity_smooth' in streams:
        data['speed_mps'] = streams['velocity_smooth'].data
    if 'grade_smooth' in streams:
        data['grade_pct'] = streams['grade_smooth'].data
    if 'moving' in streams:
        data['moving'] = streams['moving'].data
    if 'temp' in streams:
        data['temp_c'] = streams['temp'].data

    return pd.DataFrame(data)


def fallback_to_local_file(export_path: Path, activity_id: int):
    """If API fails, try to parse whatever file exists in the export."""
    activity_file = find_activity_file(export_path / "activities", activity_id)
    if activity_file is None:
        log.warning(f"No local file found for {activity_id}. Metadata only.")
        return

    if activity_file.suffix in ('.fit',) or str(activity_file).endswith('.fit.gz'):
        streams_df = parse_fit_file(activity_file)
        source = 'fit_file'
    else:
        streams_df = parse_gpx_file(activity_file)
        source = 'gpx_file'

    data_quality = assess_data_quality(streams_df, db.get_activity(activity_id).device_source)
    db.update_activity_quality(activity_id, data_quality, import_source=source)
    process_and_store_streams(activity_id, streams_df)


def find_activity_file(activities_dir: Path, activity_id: int) -> Path | None:
    """Search for .fit, .fit.gz, .gpx, or .gpx.gz matching this activity ID."""
    for ext in ['.fit', '.fit.gz', '.gpx', '.gpx.gz']:
        candidate = activities_dir / f"{activity_id}{ext}"
        if candidate.exists():
            return candidate
    # Some exports nest files in subdirectories — recursive search
    for candidate in activities_dir.rglob(f"{activity_id}.*"):
        if candidate.suffix in ('.fit', '.gz', '.gpx'):
            return candidate
    return None


def classify_device(activity_date: datetime) -> str:
    """Classify device source based on known transition date."""
    DEVICE_CUTOVER = datetime(2025, 12, 25, tzinfo=timezone.utc)
    if activity_date < DEVICE_CUTOVER:
        return 'phone_strava'
    else:
        return 'garmin_watch'


def assess_data_quality(streams_df: pd.DataFrame, device_source: str) -> str:
    """
    Classify data completeness:
    - 'full': has HR, cadence, GPS, altitude (Garmin watch runs)
    - 'limited': has GPS but missing HR or cadence (phone runs)
    - 'minimal': missing GPS (treadmill) or very sparse data
    """
    has_hr = 'heartrate' in streams_df.columns and streams_df['heartrate'].notna().mean() > 0.5
    has_cadence = 'cadence' in streams_df.columns and streams_df['cadence'].notna().mean() > 0.5
    has_gps = 'latitude' in streams_df.columns and streams_df['latitude'].notna().mean() > 0.5

    if has_hr and has_cadence and has_gps:
        return 'full'
    elif has_gps:
        return 'limited'
    else:
        return 'minimal'
```

#### 4.4.3 Rate Limit Estimation

At 2 API calls per activity (detail + streams) and Strava's limit of 100 requests per 15 minutes:

| Activity count | Estimated time | Notes |
|----------------|---------------|-------|
| 50 | ~20 minutes | Single batch |
| 200 | ~1.5 hours | 4 batches with cooldowns |
| 500 | ~3.5 hours | Run overnight |
| 1000+ | ~7 hours | Daily limit (1000 req/day) may apply; script resumes next day |

The script is fully resumable — it skips activities that already have streams, so you can stop/restart anytime. Progress is logged to console.

#### 4.4.4 `scripts/import_garmin_fit_overlay.py` (Garmin FIT → Strava-keyed DB)

Implements **§4.4.1a**. Request the archive from [Garmin account data management](https://www.garmin.com/account/datamanagement/) (delivery may take days). Suggested CLI: `python -m runscope.scripts.import_garmin_fit_overlay --garmin-dir <path>` after the Strava-backed `activities` table exists.

**Selection heuristic:** Prefer candidates with `device_source == 'garmin_watch'` (or post–cutover dates) to reduce false matches with phone Strava activities.

```python
def import_garmin_overlay(garmin_path: Path, db, session):
    """
    For each .fit under garmin_path, match at most one Strava activity
    using start time + distance (§4.4.1a). Replace streams and reprocess.
    """
    garmin_fit_dir = find_garmin_activities_dir(garmin_path)
    for fit_file in garmin_fit_dir.rglob("*.fit"):
        meta = read_fit_summary(fit_file)  # start_utc, distance_m, sport
        if meta.sport != "running":
            continue
        activity = db.find_strava_activity_by_time_and_distance(
            meta.start_utc,
            meta.distance_m,
            time_tol_sec=120,
            dist_frac_tol=0.02,
        )
        if activity is None:
            log.warning("No unique match for %s", fit_file)
            continue
        streams_df = parse_fit_file(fit_file)
        process_and_store_streams(session, activity.id, streams_df, import_source="garmin_fit")
        activity.data_quality = "full"
```

Garmin filenames are device-generated (e.g. `2025-12-28-08-15-30.fit`) and **never** equal Strava activity IDs.

#### 4.4.5 FIT File Parsing (`core/fit_parser.py`)

```python
from fitparse import FitFile
import gzip

def parse_fit_file(filepath: Path) -> pd.DataFrame:
    """
    Parse a .fit or .fit.gz file into a DataFrame with one row per record.
    FIT files from Garmin contain 'record' messages at ~1 Hz with:
    - timestamp, position_lat, position_long, altitude
    - heart_rate, cadence, speed, distance
    - temperature, grade (on some devices)
    """
    if filepath.suffix == '.gz':
        with gzip.open(filepath, 'rb') as f:
            fitfile = FitFile(f)
    else:
        fitfile = FitFile(str(filepath))

    records = []
    start_time = None

    for record in fitfile.get_messages('record'):
        data = {}
        for field in record.fields:
            data[field.name] = field.value

        if start_time is None:
            start_time = data.get('timestamp')

        # Convert to standardized schema
        row = {
            'timestamp': data.get('timestamp'),
            'time_offset_sec': (data['timestamp'] - start_time).total_seconds() if start_time else 0,
            'latitude': semicircles_to_degrees(data.get('position_lat')),
            'longitude': semicircles_to_degrees(data.get('position_long')),
            'altitude_m': data.get('altitude'),        # meters (enhanced_altitude if available)
            'heartrate': data.get('heart_rate'),
            'cadence': data.get('cadence', 0) * 2,    # Garmin reports half-cycles → double for spm
            'speed_mps': data.get('speed'),            # m/s (enhanced_speed if available)
            'distance_m': data.get('distance'),        # cumulative meters
            'temp_c': data.get('temperature'),
        }
        records.append(row)

    return pd.DataFrame(records)


def semicircles_to_degrees(semicircles):
    """Convert Garmin semicircle coordinates to decimal degrees."""
    if semicircles is None:
        return None
    return semicircles * (180.0 / 2**31)
```

#### 4.4.6 GPX File Parsing (`core/gpx_parser.py`)

```python
import gpxpy

def parse_gpx_file(filepath: Path) -> pd.DataFrame:
    """
    Parse a .gpx or .gpx.gz file. GPX files from phone-based Strava
    contain GPS coordinates + timestamps + elevation. HR and cadence
    may be in extensions but are often absent.
    """
    if filepath.suffix == '.gz':
        with gzip.open(filepath, 'rt') as f:
            gpx = gpxpy.parse(f)
    else:
        with open(filepath, 'r') as f:
            gpx = gpxpy.parse(f)

    records = []
    start_time = None
    cumulative_distance = 0.0
    prev_point = None

    for track in gpx.tracks:
        for segment in track.segments:
            for point in segment.points:
                if start_time is None:
                    start_time = point.time

                # Calculate distance from previous point
                if prev_point:
                    cumulative_distance += point.distance_3d(prev_point) or 0

                # Extract HR/cadence from extensions if present
                hr = extract_extension(point, 'hr') or extract_extension(point, 'heartrate')
                cadence = extract_extension(point, 'cadence')

                # Compute instantaneous speed from adjacent points
                speed = point.speed_between(prev_point) if prev_point else 0

                row = {
                    'timestamp': point.time,
                    'time_offset_sec': (point.time - start_time).total_seconds(),
                    'latitude': point.latitude,
                    'longitude': point.longitude,
                    'altitude_m': point.elevation,
                    'heartrate': int(hr) if hr else None,
                    'cadence': int(cadence) if cadence else None,
                    'speed_mps': speed,
                    'distance_m': cumulative_distance,
                    'temp_c': None,
                }
                records.append(row)
                prev_point = point

    return pd.DataFrame(records)


def extract_extension(point, name):
    """Extract a value from GPX track point extensions."""
    for ext in point.extensions:
        for child in ext:
            tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
            if tag.lower() == name.lower():
                return child.text
    return None
```

#### 4.4.7 Max HR Auto-Tracking

During import (and on every new activity sync), the system checks if the activity's max HR exceeds the stored `max_hr_observed`:

```python
def update_max_hr_observed(activity_max_hr: int):
    """If this activity's peak HR exceeds our recorded max, update it."""
    current_max = get_setting('max_hr_observed')
    if activity_max_hr and activity_max_hr > int(current_max):
        set_setting('max_hr_observed', str(activity_max_hr))
        log.info(f"New max HR observed: {activity_max_hr} bpm (was {current_max})")
        # Don't auto-update zones — just surface this in the Settings UI
        # with a prompt: "You hit {activity_max_hr} bpm on {date}. Update your max HR?"
```

#### 4.4.8 LTHR Auto-Refinement

Once the user confirms 3+ quality efforts of type 'tempo' or 'threshold', the system can estimate LTHR:

```python
def estimate_lthr_from_efforts():
    """
    LTHR estimation: take confirmed tempo/threshold efforts,
    use the average HR during the steady-state portion (middle 60% of effort).
    The median of these values approximates LTHR.
    """
    efforts = db.get_confirmed_quality_efforts(types=['tempo', 'threshold'], min_count=3)
    if len(efforts) < 3:
        return None

    lthr_estimates = []
    for effort in efforts:
        streams = db.get_activity_streams(effort.activity_id)
        # Take middle 60% to avoid warmup/cooldown
        n = len(streams)
        steady_state = streams.iloc[int(n * 0.2):int(n * 0.8)]
        avg_hr = steady_state['heartrate'].mean()
        lthr_estimates.append(avg_hr)

    estimated_lthr = int(np.median(lthr_estimates))
    current_lthr = int(get_setting('lthr'))

    if abs(estimated_lthr - current_lthr) > 3:  # Only suggest if meaningfully different
        log.info(f"LTHR re-estimate: {estimated_lthr} bpm (current setting: {current_lthr})")
        # Surface in Settings UI: "Based on your recent efforts, your LTHR may be ~{estimated_lthr}."
        return estimated_lthr
    return None
```

#### 4.4.9 LTHR Field Test Protocol

Available in the Settings UI as a reference:

> **30-Minute LTHR Field Test**
> 1. Warm up for 15 minutes (easy pace)
> 2. Run 30 minutes at the hardest sustainable pace you can hold (like a race effort)
> 3. Hit the lap button at minute 10 — your LTHR is the average HR from minute 10 to minute 30
> 4. Cool down
>
> The system will auto-detect this as a quality effort. Confirm it, then update your LTHR in Settings.

---

## 5. Data Processing Pipeline

### 5.1 Stream Processing (`stream_processor.py`)

When a new activity arrives (from file import or API sync), the streams DataFrame is standardized and enriched:

1. **Normalize schema** — Whether from FIT, GPX, or Strava API, align into a standard DataFrame: `time_offset_sec`, `latitude`, `longitude`, `altitude_m`, `heartrate`, `cadence`, `speed_mps`, `distance_m`, `temp_c`, `moving`.
2. **Fill gaps** — Interpolate short gaps (< 5 sec) in GPS and HR; flag longer gaps as stopped/paused.
3. **Compute grade** — If not present, derive from altitude and distance: `grade_pct = Δalt / Δdist × 100` with smoothing.
4. **Compute moving flag** — If not present, flag as stopped when speed < 0.5 m/s for > 10 sec.
5. **Compute splits** — Walk through distance array, cut at each mile (or km) boundary, aggregate HR/pace/cadence/elevation for that segment.
6. **Compute laps** — From Strava lap data (API sync) or from FIT file lap messages (file import). GPX files don't have laps; generate auto-laps from splits.
7. **Compute HR zones** — For each second, classify into zone 1-5 based on user settings, then aggregate time-in-zone. Skip for activities without HR data (`data_quality = 'limited'`).
8. **Compute elevation profile** — Cumulative gain/loss, steepest segments. Apply noise filter for GPS-derived elevation (phone data is noisy).
9. **Store** — Write to `activity_streams`, `activity_splits`, `activity_laps`, `hr_zone_distribution`.

**Data quality handling:** Activities with `data_quality = 'limited'` (phone-recorded, pre-Dec 2025) will have complete GPS and pace data but may be missing HR and cadence. The UI shows a subtle badge on these activities. TSS cannot be computed without HR — these activities use pace-based estimated TSS (rTSS) instead.

### 5.2 TSS Calculation (`training_load.py`)

Training Stress Score using heart rate (hrTSS):

```
hrTSS = (duration_sec × hrIF² × 100) / 3600

where:
  LTHR    = lactate threshold heart rate (user setting, ~zone 4 boundary)
  hrIF    = intensity factor = avg_hr_during_activity / LTHR
```

After each new TSS:
- Update `daily_training_load` for that date
- Recalculate CTL (42-day exponential moving average of daily TSS)
- Recalculate ATL (7-day exponential moving average of daily TSS)
- TSB = CTL - ATL (positive = fresh, negative = fatigued)
- Ramp rate = CTL change over last 7 days (flag if > 8 pts/week — injury risk)

### 5.3 Quality Effort Detection (`prediction_engine.py`)

Auto-detection heuristics — flag an activity as a potential quality effort if:

| Criterion | Logic | Effort Type |
|-----------|-------|-------------|
| Strava workout_type | `workout_type == 1` (race) | `race` |
| Sustained high HR | >85% max HR for >80% of moving time, distance ≥ 3 mi | `threshold` |
| Fast for distance | Pace faster than recent 30-day avg by > 1 min/mi | `tempo` |
| Negative split + high effort | Back half faster than front, avg HR > zone 3 | `tempo` |
| User-tagged | Manual flag from dashboard | any |

When auto-detected, the UI shows a banner: *"This looks like a quality [tempo] effort. Use it for race predictions?"* with Confirm / Dismiss buttons.

---

## 6. Analysis Engine

### 6.1 Post-Run Analysis (`analysis_engine.py`)

Rule-based engine that produces structured observations for each activity. No LLM required.

#### Cardiac Drift Detection
```python
def detect_cardiac_drift(streams_df):
    """Compare avg HR in first half vs second half at similar pace."""
    midpoint = len(streams_df) // 2
    first_half = streams_df.iloc[:midpoint]
    second_half = streams_df.iloc[midpoint:]

    # Only compare if pace is relatively steady (< 15% variation)
    pace_cv = streams_df['speed_mps'].std() / streams_df['speed_mps'].mean()
    if pace_cv > 0.15:
        return None

    drift_bpm = second_half['heartrate'].mean() - first_half['heartrate'].mean()
    drift_pct = drift_bpm / first_half['heartrate'].mean() * 100

    if drift_pct > 5:
        return {
            'type': 'cardiac_drift',
            'severity': 'warning' if drift_pct > 10 else 'info',
            'message': f'Cardiac drift of {drift_pct:.1f}% ({drift_bpm:.0f} bpm) detected — '
                       f'possible dehydration, heat, or insufficient aerobic base.',
            'value': drift_pct
        }
```

#### Full List of Checks

| Check | What It Flags | Severity |
|-------|--------------|----------|
| **Cardiac drift** | HR rises >5% in second half at steady pace | info/warning |
| **Positive/negative split** | Back half >15 sec/mi faster or slower | info |
| **Pace variability** | Coefficient of variation >20% on non-hilly route | warning |
| **Cadence drop** | Cadence falls below 160 in final 25% of run | info |
| **Cadence vs grade** | Cadence drops disproportionately on hills | info |
| **HR zone overshoot** | >30% time above target zone for declared easy run | warning |
| **Best split** | Fastest mile split and how it compares to recent runs | positive |
| **Elevation effort** | Pace-adjusted effort accounting for grade | info |
| **New distance PR** | Longest run in training cycle | positive |
| **Consecutive day load** | 3+ days without rest; ramp rate concern | warning |
| **Shoe mileage alert** | Gear approaching/exceeding retirement threshold | warning |

### 6.2 Observation Format

Each analysis check returns a structured dict:

```python
{
    'type': 'cardiac_drift',        # machine-readable
    'category': 'physiology',       # physiology | pacing | form | milestone | gear
    'severity': 'warning',          # positive | info | warning
    'title': 'Cardiac Drift Detected',
    'message': 'Your HR rose 8.2% in the second half...',
    'data': { ... }                 # supporting numbers for charts
}
```

The UI groups these by severity and shows them in a "Run Notes" panel on the activity detail page.

---

## 7. Race Prediction Engine

### 7.1 Methods

Three complementary approaches, displayed side-by-side:

#### Riegel Formula
```
T2 = T1 × (D2 / D1) ^ 1.06

T1 = known time, D1 = known distance, D2 = target distance
```
Simple, widely used. Best for extrapolating from a recent race or time trial.

#### VDOT (Jack Daniels)
```
1. From a known time/distance, compute VO2 for that effort
2. Convert VO2 → VDOT using Daniels' oxygen cost and drop-dead formulas
3. For each target distance, invert to find predicted time at that VDOT
```

Implementation: Build a lookup table (or use the analytical approximations) for the standard VDOT tables (30-85 range). The Python library `vdot` exists but is minimal — better to implement the formulas directly from Daniels' Running Formula equations.

VDOT also gives **training paces** (Easy, Marathon, Threshold, Interval, Repetition) which can be displayed on the dashboard.

#### McMillan-Style Adjustments
McMillan's calculator adds adjustments for:
- Training volume (higher mileage → better endurance factor)
- Terrain (trail adjustment)
- Conditions (heat, altitude)

We'll implement a simplified version: base Riegel/VDOT prediction with a volume-adjustment factor derived from recent weekly mileage vs. standard thresholds.

### 7.2 Prediction Confidence

| Confidence | Criteria |
|------------|----------|
| High | Confirmed race result within last 6 weeks; target distance ≤ 2× source distance |
| Medium | Confirmed tempo/threshold within last 8 weeks; target ≤ 4× source |
| Low | Stale data (>8 weeks), large distance extrapolation, or only auto-detected efforts |

### 7.3 Prediction Display

The predictions view shows:

- Current VDOT (with trend over time chart)
- Predicted times for 5K, 10K, 10 Mile, Half Marathon, Marathon
- All three methods side-by-side, highlighted where they agree
- Source effort used (with link to that activity)
- Daniels training paces (Easy, Marathon, Threshold, Interval, Rep)
- Confidence badge per prediction

---

## 8. Dashboard UI

### 8.1 Views / Pages

The frontend is a single-page app with hash-based routing (`#/dashboard`, `#/activity/123`, etc.).

#### Main Dashboard (`#/dashboard`)

**Top row — Key metrics cards:**
- Current fitness (CTL) with trend arrow
- Current form (TSB) with "Ready to race" / "Building" / "Fatigued" label
- This week's mileage vs. plan
- Current VDOT

**Middle — Charts:**
- **Fitness/Fatigue/Form chart** (CTL, ATL, TSB over last 12 weeks) — line chart
- **Weekly mileage bar chart** (last 12 weeks, stacked by zone if desired)
- **HR zone distribution** — stacked area chart over last 12 weeks showing training composition shift

**Bottom — Recent Activities:**
- Table of last 10 activities: date, name, distance, time, pace, avg HR, TSS
- Click any row → activity detail view
- Auto-suggested quality efforts show a subtle highlight badge

#### Activity Detail (`#/activity/:id`)

This is the Garmin Connect equivalent. Sections:

1. **Header**: Activity name, date, total distance, elapsed time, moving time, calories
2. **Route Map**: Leaflet map with GPS trace, color-coded by pace or HR
3. **Pace Chart**: Per-second pace smoothed (30-sec rolling avg) as line chart, with split markers
4. **Heart Rate Chart**: Per-second HR line, zone bands as background colors
5. **Elevation Profile**: Area chart, color-coded by grade severity
6. **Cadence Chart**: Per-second cadence line
7. **Splits Table**: Mile splits with pace, HR, cadence, elevation gain/loss
8. **HR Zone Breakdown**: Horizontal stacked bar showing time in each zone
9. **Run Notes Panel**: Analysis engine output — cardiac drift, pacing observations, PRs, etc.
10. **Quality Effort Banner** (if applicable): "Use for predictions?" confirm/dismiss

#### Race Predictions (`#/predictions`)

- Current predictions table (5K through marathon, three methods)
- VDOT trend chart over time
- Training paces table
- History of quality efforts used

#### Training Load (`#/training`)

- Full fitness/fatigue/form chart (zoomable, 6 mo default)
- Ramp rate warning zones
- Weekly TSS totals
- Rest day tracking

#### Gear (`#/gear`)

- List of shoes with mileage bars (green → yellow → red as approaching retirement)
- Click to see activities per shoe
- Manual add/retire shoe (supplements Strava gear data)

#### Settings (`#/settings`)

- HR zones configuration (manual entry, since you know your actual max HR)
- Strava connection status, re-auth button
- Polling interval
- Split unit preference (mile/km)
- Shoe retirement threshold

### 8.2 UI Component Patterns

**Charts:** All time-series charts use Chart.js with:
- Zoom/pan via `chartjs-plugin-zoom`
- Crosshair cursor for precise data reading
- Consistent color palette: HR = red, pace = blue, cadence = green, elevation = brown

**Tables:** Sortable by column, alternating row shading, click-to-navigate.

**Responsive:** Basic responsive layout (CSS grid), but optimized for desktop browser.

---

## 9. Configuration (`config.py`)

```python
from pathlib import Path

# Paths
BASE_DIR = Path(__file__).parent
DB_PATH = BASE_DIR / "runscope.db"
TOKEN_PATH = BASE_DIR / "tokens.json"

# Strava
STRAVA_CLIENT_ID = ""       # Set during first-run setup
STRAVA_CLIENT_SECRET = ""   # Set during first-run setup
STRAVA_REDIRECT_URI = "http://localhost:8000/auth/callback"
STRAVA_SCOPES = "read,activity:read_all"

# Supported activity types
SUPPORTED_ACTIVITY_TYPES = {"Run", "TrailRun", "VirtualRun", "Treadmill"}

# Polling
POLLING_INTERVAL_SEC = 300  # 5 minutes

# HR Zones (customize to your actual zones)
# Based on max HR of 185 (observed during 5K PR, all-out effort)
# These are overridden by user_settings table values
DEFAULT_HR_ZONES = {
    1: {"name": "Easy",      "min": 0,   "max": 126},   # < 68% max
    2: {"name": "Aerobic",   "min": 127, "max": 145},   # 68-78% max
    3: {"name": "Tempo",     "min": 146, "max": 157},   # 79-85% max
    4: {"name": "Threshold", "min": 158, "max": 170},   # 85-92% max
    5: {"name": "VO2max",    "min": 171, "max": 185},   # 92-100% max
}

MAX_HR = 185          # Observed during all-out 5K PR; may be ~97-98% of true max
MAX_HR_OBSERVED = 185 # System updates this if a higher value is ever recorded
RESTING_HR = 52       # From Garmin Connect; update periodically
LTHR = 165            # Estimated at ~89% of max HR; auto-refines from quality efforts

# Prediction
RIEGEL_EXPONENT = 1.06
VDOT_STALE_WEEKS = 8  # After this, predictions drop to "low confidence"

# Gear
DEFAULT_SHOE_RETIREMENT_MILES = 500

# Analysis thresholds
CARDIAC_DRIFT_THRESHOLD_PCT = 5.0
PACE_VARIABILITY_THRESHOLD_CV = 0.20
CADENCE_DROP_THRESHOLD = 160
HR_OVERSHOOT_THRESHOLD_PCT = 0.30
RAMP_RATE_WARNING = 8.0  # CTL points per week
```

---

## 10. Key Python Libraries

```
# requirements.txt
fastapi>=0.100.0
uvicorn>=0.22.0
sqlalchemy>=2.0
aiosqlite>=0.19.0
stravalib>=1.6
fitparse>=0.0.6
gpxpy>=1.6.0
pandas>=2.0
numpy>=1.24
apscheduler>=3.10
httpx>=0.24
python-dotenv>=1.0
```

---

## 11. Development Phases

### Phase 1: Foundation + Import Pipeline (Week 1-2)
- [ ] Project scaffolding, FastAPI app, SQLite schema
- [ ] Strava OAuth flow (needed for API backfill + ongoing sync — first-time auth, token refresh)
- [ ] FIT file parser (`core/fit_parser.py`) — Strava-export FIT **and** Garmin export FIT
- [ ] GPX file parser (`core/gpx_parser.py`) — Strava bulk GPX fallback (expect missing HR)
- [ ] Strava API streams fetcher (`core/strava_client.py`) — `get_activity_streams` with `heartrate`, `time`, `latlng`, …
- [ ] Hybrid import (`scripts/import_strava_export.py`):
  - Pass 1: Parse `activities.csv` for metadata (instant)
  - Pass 2: Enrich via Strava API streams (rate-limited, **resumable** checkpoint file)
  - Pass 3 (optional, **recommended for HR history**): `scripts/import_garmin_fit_overlay.py` — scan Garmin export folder, match FIT → existing activity by **start time ± 120s** and **distance ± 2%**, replace/merge stream rows
  - Fallback: local GPX from Strava ZIP when API fails
- [ ] Device source classification (phone vs Garmin based on Dec 25 cutoff)
- [ ] Data quality assessment per activity
- [ ] Stream processing pipeline (splits, zones, elevation)
- [ ] Basic activity detail page (route map, pace chart, HR chart, splits table)
- [ ] Run bulk import / backfill — **API phase may take hours**; Garmin overlay can run after

### Phase 2: Dashboard + Ongoing Sync (Week 3-4)
- [ ] APScheduler polling for new activities going forward
- [ ] Manual "Sync Now" button
- [ ] Main dashboard view (recent activities, weekly mileage)
- [ ] Activity list with sorting/filtering
- [ ] HR zone distribution charts
- [ ] Elevation profile and cadence charts on activity detail
- [ ] Gear/shoe tracking (import from export's `gear.csv` / `shoes.csv` + Strava API sync)
- [ ] Data quality badges on activities with limited sensor data
- [ ] Document import UX: “Strava GPX only” vs “API enriched” vs “Garmin FIT merged”

### Phase 3: Training Load (Week 5)
- [ ] TSS calculation per activity
- [ ] Daily CTL/ATL/TSB computation
- [ ] Fitness/fatigue/form chart
- [ ] Ramp rate warnings
- [ ] Backfill TSS for historical activities

### Phase 4: Predictions (Week 6)
- [ ] Quality effort auto-detection engine
- [ ] User confirmation UI (banner on activity detail)
- [ ] VDOT calculation and lookup tables
- [ ] Riegel formula implementation
- [ ] McMillan-style adjustments
- [ ] Predictions view with trend chart
- [ ] Training paces from VDOT

### Phase 5: Analysis Engine (Week 7)
- [ ] Post-run analysis checks (all 11 listed in Section 6)
- [ ] Run Notes panel on activity detail
- [ ] Color-coded route map (pace or HR gradient)
- [ ] Anomaly flags integrated with dashboard

### Phase 6: Polish + Automation (Week 8)
- [ ] APScheduler polling integration (auto-sync)
- [ ] Manual sync button
- [ ] Dashboard polish (chart interactions, zoom, crosshair)
- [ ] Settings page (HR zones, thresholds, gear management)
- [ ] CSV export utility
- [ ] README and setup documentation

### Future Phases (Not in Scope for v1)
- Email reports (post-run summary, weekly digest)
- Claude API integration for narrative coaching summaries
- Weather data integration (OpenWeatherMap historical API)
- Training plan builder with periodization
- Interval / workout structure detection from stream data
- Comparative analysis (this run vs. same route previously)
- Cloud hosting option

---

## 12. Assumptions & Resolved Items

### Resolved Configuration
1. **Max HR = 185 bpm** — observed during all-out 5K PR. Likely ~97-98% of true max. System tracks `max_hr_observed` and prompts if a higher value is ever recorded.
2. **Resting HR = 52 bpm** — from Garmin Connect. Update periodically in Settings.
3. **LTHR = 165 bpm (estimated)** — ~89% of max HR. System will auto-refine once 3+ tempo/threshold efforts are confirmed. LTHR field test protocol available in Settings.
4. **Split unit = miles** (imperial) as default.
5. **Polling interval = 5 min** — for Strava API sync of new activities going forward.
6. **SQLite is sufficient** — single user, ~1.8M stream rows for 500 activities, well within SQLite capacity with proper indexing.
7. **Historical rich streams** — Strava bulk **GPX** is **not** relied upon for per-second HR (often absent). Plan: **Strava Streams API** backfill (same activity IDs as `activities.csv`) and/or **Garmin Connect `.fit` export** merged by time/distance. The Strava ZIP remains the best **offline index** of IDs and summary metadata.
8. **Treadmill runs included** — stored with `data_quality = 'minimal'` (no GPS, possibly no cadence). TSS computed from HR or estimated from pace.
9. **Device transition: Dec 25, 2025** — Activities before this date classified as `phone_strava` (limited HR/cadence). After as `garmin_watch` (full sensor data). The system uses this to set appropriate data quality expectations and avoid penalizing older data in analysis.

### Remaining Assumptions
1. **Cadence from phone is unreliable** — phone-recorded activities may have step-counter cadence but it's inconsistent. The analysis engine skips cadence checks for `data_quality = 'limited'` activities.
2. **Elevation from phone GPS is noisy** — the system applies a smoothing filter for phone-sourced elevation data to avoid inflated gain/loss.
3. **Gear mapping may be incomplete** — the Strava export's `gear.csv` has gear assignments, but some activities may have no gear assigned. The UI allows manual gear assignment post-import.

### Design Decisions
1. **Multiple ingest paths, one processing pipeline.** Strava API streams, Garmin FIT files, Strava export GPX/FIT, and CSV skeletons all normalize into the same stream `DataFrame` schema, then flow through `stream_processor.py`. This keeps splits, zones, and TSS consistent regardless of whether HR came from Strava servers or a Garmin file.
2. **LTHR auto-refinement is advisory, not automatic.** The system suggests an updated LTHR but doesn't change zones without user confirmation. Changing LTHR/zones retroactively would require recalculating all historical TSS and zone distributions.
3. **Phone-era activities are still valuable for distance/pace trends.** Even without HR, they contribute to weekly mileage, pace trends, route history, and prediction inputs (if user confirms them as quality efforts based on pace alone).

---

## 13. File Reference for Cursor

When developing in Cursor, reference this spec by section number. The implementation order in Phase 1 is:

```
1.  config.py                          → Section 9
2.  db/schema.sql                      → Section 3
3.  db/models.py                       → Section 3 (ORM version)
4.  core/strava_client.py              → Section 4.1 (OAuth) + 4.2 (API streams)
5.  core/fit_parser.py                 → Section 4.4 (FIT / Garmin source of truth)
6.  core/gpx_parser.py                 → Section 4.4 (Strava GPX fallback)
7.  core/stream_processor.py           → Section 5.1
8.  core/zone_calculator.py            → Section 3.5 (HR zone config)
9.  scripts/import_strava_export.py    → Section 4.4 (CSV + API + GPX fallback)
10. scripts/import_garmin_fit_overlay.py → Section 1.4 / 4.4 (Garmin FIT merge)
11. main.py                            → Section 2.2
12. api/routes_activities.py           → activity detail endpoint
13. static/activity_detail.js          → Section 8.1
```

Phase 1 assumes **Strava OAuth** is configured before **API stream backfill**. **Garmin FIT overlay** can ship immediately after `fit_parser` + DB merge logic, in parallel with or after API backfill.

Point Cursor at each section when building that module.
