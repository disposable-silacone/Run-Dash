-- RunScope SQLite schema (reference) — Section 3 of tech spec
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS gear (
    id              TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    brand           TEXT,
    model           TEXT,
    total_distance_m REAL DEFAULT 0,
    retired         INTEGER DEFAULT 0,
    retirement_distance_m REAL DEFAULT 804672,
    notes           TEXT,
    created_at      TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS activities (
    id                  INTEGER PRIMARY KEY,
    name                TEXT NOT NULL,
    description         TEXT,
    activity_type       TEXT NOT NULL,
    start_date          TEXT NOT NULL,
    start_date_local    TEXT NOT NULL,
    timezone            TEXT,
    elapsed_time_sec    INTEGER NOT NULL,
    moving_time_sec     INTEGER NOT NULL,
    distance_m          REAL NOT NULL,
    total_elevation_m   REAL,
    avg_speed_mps       REAL,
    max_speed_mps       REAL,
    avg_heartrate       REAL,
    max_heartrate       INTEGER,
    avg_cadence         REAL,
    calories            INTEGER,
    suffer_score        INTEGER,
    avg_temp_c          REAL,
    weather_summary     TEXT,
    gear_id             TEXT,
    strava_map_polyline TEXT,
    has_streams         INTEGER DEFAULT 0,
    is_quality_effort   INTEGER DEFAULT 0,
    quality_effort_type TEXT,
    tss                 REAL,
    device_source       TEXT,
    data_quality        TEXT DEFAULT 'full',
    import_source       TEXT,
    notes               TEXT,
    created_at          TEXT DEFAULT (datetime('now')),
    updated_at          TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS activity_streams (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id     INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    time_offset_sec INTEGER NOT NULL,
    latitude        REAL,
    longitude       REAL,
    altitude_m      REAL,
    heartrate       INTEGER,
    cadence         INTEGER,
    speed_mps       REAL,
    distance_m      REAL,
    grade_pct       REAL,
    temp_c          REAL,
    moving          INTEGER
);

CREATE INDEX IF NOT EXISTS idx_streams_activity ON activity_streams(activity_id);
CREATE INDEX IF NOT EXISTS idx_streams_time ON activity_streams(activity_id, time_offset_sec);

CREATE TABLE IF NOT EXISTS activity_splits (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id     INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    split_number    INTEGER NOT NULL,
    split_unit      TEXT NOT NULL DEFAULT 'mile',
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

CREATE INDEX IF NOT EXISTS idx_splits_activity ON activity_splits(activity_id);

CREATE TABLE IF NOT EXISTS activity_laps (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id     INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    lap_index       INTEGER NOT NULL,
    start_index     INTEGER,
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
    lap_trigger     TEXT
);

CREATE TABLE IF NOT EXISTS hr_zone_distribution (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id     INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    zone_number     INTEGER NOT NULL,
    zone_name       TEXT NOT NULL,
    zone_min_bpm    INTEGER NOT NULL,
    zone_max_bpm    INTEGER NOT NULL,
    time_in_zone_sec INTEGER NOT NULL,
    pct_of_total    REAL NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_zones_activity ON hr_zone_distribution(activity_id);

CREATE TABLE IF NOT EXISTS daily_training_load (
    date            TEXT PRIMARY KEY,
    daily_tss       REAL DEFAULT 0,
    ctl             REAL,
    atl             REAL,
    tsb             REAL,
    ramp_rate       REAL,
    activity_count  INTEGER DEFAULT 0
);

CREATE TABLE IF NOT EXISTS quality_efforts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    activity_id     INTEGER NOT NULL REFERENCES activities(id) ON DELETE CASCADE,
    effort_type     TEXT NOT NULL,
    distance_m      REAL NOT NULL,
    time_sec        INTEGER NOT NULL,
    pace_per_mile   REAL NOT NULL,
    vdot            REAL,
    auto_detected   INTEGER DEFAULT 1,
    user_confirmed  INTEGER DEFAULT 0,
    detection_reason TEXT,
    created_at      TEXT DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS race_predictions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    computed_date   TEXT NOT NULL,
    source_effort_id INTEGER REFERENCES quality_efforts(id),
    method          TEXT NOT NULL,
    vdot_value      REAL,
    pred_5k_sec     INTEGER,
    pred_10k_sec    INTEGER,
    pred_10mi_sec   INTEGER,
    pred_half_sec   INTEGER,
    pred_marathon_sec INTEGER,
    confidence      TEXT
);

CREATE TABLE IF NOT EXISTS user_settings (
    key             TEXT PRIMARY KEY,
    value           TEXT NOT NULL,
    updated_at      TEXT DEFAULT (datetime('now'))
);
