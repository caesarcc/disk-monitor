-- Initial local-only snapshot schema. JSONL cleanup files remain external
-- and are never modified by the application.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    duration_ms INTEGER,
    app_version TEXT NOT NULL,
    engine_version TEXT,
    python_version TEXT NOT NULL,
    platform TEXT NOT NULL,
    config_json TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS root_snapshots (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    root_path TEXT NOT NULL,
    root_kind TEXT NOT NULL,
    bytes_total INTEGER NOT NULL,
    files_count INTEGER NOT NULL,
    directories_count INTEGER NOT NULL,
    PRIMARY KEY (run_id, root_path)
);

CREATE TABLE IF NOT EXISTS directory_snapshots (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    root_path TEXT NOT NULL,
    path TEXT NOT NULL,
    bytes_total INTEGER NOT NULL,
    file_count INTEGER NOT NULL,
    small_file_count INTEGER NOT NULL,
    small_bytes INTEGER NOT NULL,
    PRIMARY KEY (run_id, root_path, path)
);

CREATE TABLE IF NOT EXISTS chrome_profile_snapshots (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    profile_name TEXT NOT NULL,
    profile_path TEXT NOT NULL,
    bytes_total INTEGER NOT NULL,
    files_count INTEGER NOT NULL,
    directories_count INTEGER NOT NULL,
    PRIMARY KEY (run_id, profile_path)
);

CREATE TABLE IF NOT EXISTS chrome_directory_snapshots (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    profile_path TEXT NOT NULL,
    relative_path TEXT NOT NULL,
    bytes_total INTEGER NOT NULL,
    files_count INTEGER NOT NULL,
    PRIMARY KEY (run_id, profile_path, relative_path)
);

CREATE TABLE IF NOT EXISTS chrome_origin_snapshots (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    profile_path TEXT,
    origin TEXT NOT NULL,
    usage_bytes INTEGER,
    last_accessed TEXT,
    last_modified TEXT,
    storage_type TEXT,
    source_report TEXT,
    collected_at TEXT NOT NULL,
    PRIMARY KEY (run_id, profile_path, origin, storage_type)
);

CREATE TABLE IF NOT EXISTS scan_errors (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    component TEXT NOT NULL,
    path TEXT,
    operation TEXT NOT NULL,
    kind TEXT NOT NULL,
    message TEXT NOT NULL,
    occurred_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS alerts (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    level TEXT NOT NULL,
    rule TEXT NOT NULL,
    subject TEXT NOT NULL,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_root_snapshots_path ON root_snapshots(root_path);
CREATE INDEX IF NOT EXISTS idx_directory_snapshots_path ON directory_snapshots(path);
CREATE INDEX IF NOT EXISTS idx_profile_snapshots_path ON chrome_profile_snapshots(profile_path);
CREATE INDEX IF NOT EXISTS idx_origin_snapshots_origin ON chrome_origin_snapshots(origin);
CREATE INDEX IF NOT EXISTS idx_scan_errors_run ON scan_errors(run_id);
CREATE INDEX IF NOT EXISTS idx_alerts_run ON alerts(run_id);
