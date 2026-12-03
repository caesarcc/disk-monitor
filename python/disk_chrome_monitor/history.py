"""SQLite snapshots, migrations and historical lookup."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT,
    duration_ms INTEGER, app_version TEXT NOT NULL, engine_version TEXT,
    python_version TEXT NOT NULL, platform TEXT NOT NULL, config_json TEXT NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS root_snapshots (
    run_id TEXT NOT NULL REFERENCES runs(run_id), root_path TEXT NOT NULL,
    root_kind TEXT NOT NULL, bytes_total INTEGER NOT NULL, files_count INTEGER NOT NULL,
    directories_count INTEGER NOT NULL, PRIMARY KEY (run_id, root_path)
);
CREATE TABLE IF NOT EXISTS directory_snapshots (
    run_id TEXT NOT NULL REFERENCES runs(run_id), root_path TEXT NOT NULL, path TEXT NOT NULL,
    bytes_total INTEGER NOT NULL, file_count INTEGER NOT NULL, small_file_count INTEGER NOT NULL,
    small_bytes INTEGER NOT NULL, PRIMARY KEY (run_id, root_path, path)
);
CREATE TABLE IF NOT EXISTS chrome_profile_snapshots (
    run_id TEXT NOT NULL REFERENCES runs(run_id), profile_name TEXT NOT NULL,
    profile_path TEXT NOT NULL, bytes_total INTEGER NOT NULL, files_count INTEGER NOT NULL,
    directories_count INTEGER NOT NULL, PRIMARY KEY (run_id, profile_path)
);
CREATE TABLE IF NOT EXISTS chrome_directory_snapshots (
    run_id TEXT NOT NULL REFERENCES runs(run_id), profile_path TEXT NOT NULL,
    relative_path TEXT NOT NULL, bytes_total INTEGER NOT NULL, files_count INTEGER NOT NULL,
    PRIMARY KEY (run_id, profile_path, relative_path)
);
CREATE TABLE IF NOT EXISTS chrome_origin_snapshots (
    run_id TEXT NOT NULL REFERENCES runs(run_id), profile_path TEXT,
    origin TEXT NOT NULL, usage_bytes INTEGER, last_accessed TEXT, last_modified TEXT,
    storage_type TEXT, source_report TEXT, collected_at TEXT NOT NULL,
    PRIMARY KEY (run_id, profile_path, origin, storage_type)
);
CREATE TABLE IF NOT EXISTS scan_errors (
    run_id TEXT NOT NULL REFERENCES runs(run_id), component TEXT NOT NULL, path TEXT,
    operation TEXT NOT NULL, kind TEXT NOT NULL, message TEXT NOT NULL, occurred_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS alerts (
    run_id TEXT NOT NULL REFERENCES runs(run_id), level TEXT NOT NULL, rule TEXT NOT NULL,
    subject TEXT NOT NULL, message TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_root_snapshots_path ON root_snapshots(root_path);
CREATE INDEX IF NOT EXISTS idx_directory_snapshots_path ON directory_snapshots(path);
CREATE INDEX IF NOT EXISTS idx_profile_snapshots_path ON chrome_profile_snapshots(profile_path);
CREATE INDEX IF NOT EXISTS idx_origin_snapshots_origin ON chrome_origin_snapshots(origin);
CREATE INDEX IF NOT EXISTS idx_scan_errors_run ON scan_errors(run_id);
CREATE INDEX IF NOT EXISTS idx_alerts_run ON alerts(run_id);
"""


class HistoryStore:
    def __init__(self, database: Path):
        self.database = database
        self.database.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(self.database)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(SCHEMA)
        self.connection.execute(
            "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, datetime('now'))",
            (1,),
        )
        self.connection.commit()

    def close(self) -> None:
        self.connection.close()

    def prune_older_than(self, retention_days: int) -> int:
        cutoff = f"-{retention_days} days"
        rows = self.connection.execute(
            "SELECT run_id FROM runs WHERE julianday(replace(started_at, 'T', ' ')) < julianday('now', ?)",
            (cutoff,),
        ).fetchall()
        run_ids = [row["run_id"] for row in rows]
        if not run_ids:
            return 0
        tables = [
            "root_snapshots",
            "directory_snapshots",
            "chrome_profile_snapshots",
            "chrome_directory_snapshots",
            "chrome_origin_snapshots",
            "scan_errors",
            "alerts",
        ]
        with self.connection:
            for run_id in run_ids:
                for table in tables:
                    self.connection.execute(f"DELETE FROM {table} WHERE run_id = ?", (run_id,))
                self.connection.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))
        return len(run_ids)

    def previous_snapshot(self) -> dict[str, Any] | None:
        row = self.connection.execute(
            "SELECT run_id FROM runs WHERE status = 'ok' ORDER BY started_at DESC LIMIT 1"
        ).fetchone()
        if not row:
            return None
        run_id = row["run_id"]
        roots = [dict(item) for item in self.connection.execute(
            "SELECT root_path, root_kind, bytes_total, files_count, directories_count FROM root_snapshots WHERE run_id = ?",
            (run_id,),
        )]
        directories = [dict(item) for item in self.connection.execute(
            "SELECT root_path, path, bytes_total, file_count, small_file_count, small_bytes FROM directory_snapshots WHERE run_id = ?",
            (run_id,),
        )]
        profiles = [dict(item) for item in self.connection.execute(
            "SELECT profile_name AS name, profile_path AS path, bytes_total, files_count, directories_count FROM chrome_profile_snapshots WHERE run_id = ?",
            (run_id,),
        )]
        chrome_directories = [dict(item) for item in self.connection.execute(
            "SELECT profile_path, relative_path, bytes_total, files_count FROM chrome_directory_snapshots WHERE run_id = ?",
            (run_id,),
        )]
        origins = [dict(item) for item in self.connection.execute(
            "SELECT origin, usage_bytes, storage_type, last_accessed FROM chrome_origin_snapshots WHERE run_id = ?",
            (run_id,),
        )]
        return {"run_id": run_id, "disk": {"roots": roots, "directories": directories}, "chrome": {"profiles": profiles, "directories": chrome_directories, "origins": origins}}

    def save(self, payload: dict[str, Any]) -> None:
        execution = payload["execution"]
        run_id = execution["run_id"]
        with self.connection:
            self.connection.execute(
                "INSERT INTO runs(run_id, started_at, finished_at, duration_ms, app_version, engine_version, python_version, platform, config_json, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, execution["started_at"], execution["finished_at"], execution["duration_ms"], execution["app_version"], execution.get("engine_version"), execution["python_version"], execution["platform"], json.dumps(execution["config"], ensure_ascii=False), execution["status"]),
            )
            for root in payload.get("disk", {}).get("roots", []):
                self.connection.execute(
                    "INSERT INTO root_snapshots VALUES (?, ?, ?, ?, ?, ?)",
                    (run_id, root["root_path"], root["root_kind"], root.get("bytes_total", 0), root.get("files_count", 0), root.get("directories_count", 0)),
                )
                for directory in root.get("directories", []):
                    self.connection.execute(
                        "INSERT INTO directory_snapshots VALUES (?, ?, ?, ?, ?, ?, ?)",
                        (run_id, root["root_path"], directory["path"], directory.get("bytes_total", 0), directory.get("file_count", 0), directory.get("small_file_count", 0), directory.get("small_bytes", 0)),
                    )
            chrome = payload.get("chrome", {})
            for profile in chrome.get("profiles", []):
                self.connection.execute(
                    "INSERT INTO chrome_profile_snapshots VALUES (?, ?, ?, ?, ?, ?)",
                    (run_id, profile["name"], profile["path"], profile.get("bytes_total", 0), profile.get("files_count", 0), profile.get("directories_count", 0)),
                )
                for directory in profile.get("directories", []):
                    self.connection.execute(
                        "INSERT INTO chrome_directory_snapshots VALUES (?, ?, ?, ?, ?)",
                        (run_id, profile["path"], directory["relative_path"], directory.get("bytes_total", 0), directory.get("files_count", 0)),
                    )
            for report in chrome.get("quota_reports", []):
                for origin in report.get("origins", []):
                    self.connection.execute(
                        "INSERT INTO chrome_origin_snapshots VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (run_id, None, origin["origin"], origin.get("usage_bytes"), _timestamp_text(origin.get("last_accessed_unix")), _timestamp_text(origin.get("last_modified_unix")), origin.get("storage_type"), origin.get("source_report"), execution["finished_at"]),
                    )
            for error in payload.get("errors", []):
                self.connection.execute(
                    "INSERT INTO scan_errors VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (run_id, error.get("component", "application"), error.get("path"), error.get("operation", "unknown"), error.get("kind", "unknown"), error.get("message", ""), execution["finished_at"]),
                )
            for alert in payload.get("alerts", []):
                self.connection.execute(
                    "INSERT INTO alerts VALUES (?, ?, ?, ?, ?, ?)",
                    (run_id, alert["level"], alert["rule"], alert["subject"], alert["message"], execution["finished_at"]),
                )

    def recent_runs(self, limit: int = 30) -> list[dict[str, Any]]:
        return [dict(row) for row in self.connection.execute(
            "SELECT run_id, started_at, finished_at, duration_ms, status FROM runs ORDER BY started_at DESC LIMIT ?",
            (limit,),
        )]


def _timestamp_text(value: int | None) -> str | None:
    if value is None:
        return None
    return str(value)
