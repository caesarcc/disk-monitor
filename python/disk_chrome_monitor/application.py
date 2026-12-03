"""Application orchestration for one complete monitor execution."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import platform
from pathlib import Path
import sys
import time
from typing import Any
from uuid import uuid4

from . import __version__, scan_chrome, scan_roots
from .alerts import build_alerts, compare_with_previous
from .cleanup import read_cleanup_jsonl
from .cdp import collect_quota_reports
from .config import MonitorConfig, config_to_dict
from .history import HistoryStore
from .report.csv_report import write_large_files_csv
from .report.html_report import write_html
from .report.json_report import write_json


def run_monitor(config: MonitorConfig, *, silent: bool = False) -> dict[str, Any]:
    started_clock = time.perf_counter()
    started = datetime.now(timezone.utc)
    run_id = uuid4().hex
    history_store = HistoryStore(config.history.database) if config.history.enabled else None
    previous = history_store.previous_snapshot() if history_store else None
    scan_paths = config.scan.paths or [Path.home()]
    _progress("[1/4] iniciando leitura do disco", silent)
    disk = scan_roots(
        paths=scan_paths,
        large_file_threshold_bytes=config.scan.large_file_threshold_bytes,
        small_file_threshold_bytes=config.scan.small_file_threshold_bytes,
        min_small_files=config.scan.min_small_files,
        exclude_directory_names=config.scan.exclude,
        follow_symlinks=config.scan.follow_symlinks,
        progress=not silent,
    )
    _progress("[2/4] finalizando análise do disco", silent)
    cancelled = bool(disk.get("cancelled"))
    quota_collection = collect_quota_reports(
        cdp_url=config.chrome.cdp_url,
        fallback_dir=config.chrome.quota_fallback_dir,
        explicit_reports=config.chrome.quota_reports,
        automatic=config.chrome.auto_quota_collection,
    ) if config.chrome.enabled and not cancelled else None
    _progress("[3/4] analisando perfis e quota do Chrome", silent)
    chrome = (
        scan_chrome(
            user_data_dir=config.chrome.user_data_dir,
            quota_reports=quota_collection.paths if quota_collection else [],
        )
        if config.chrome.enabled and not cancelled
        else {"user_data_dir": None, "profiles": [], "quota_reports": [], "errors": []}
    )
    chrome["quota_collection"] = quota_collection.as_dict() if quota_collection else {"source": "disabled", "paths": [], "errors": [], "cdp_url": None}
    cleanup = read_cleanup_jsonl(config.history.cleanup_dir) if config.history.read_cleanup_jsonl else {"directory": str(config.history.cleanup_dir), "files_read": 0, "records": [], "invalid": []}
    _progress("[4/4] gerando alertas, histórico e relatórios", silent)
    payload: dict[str, Any] = {
        "execution": {
            "run_id": run_id,
            "started_at": started.isoformat(),
            "finished_at": None,
            "duration_ms": None,
            "app_version": __version__,
            "engine_version": "rust-pyo3",
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "config": config_to_dict(config),
            "status": "cancelled" if disk.get("cancelled") else "ok",
        },
        "disk": disk,
        "chrome": chrome,
        "cleanup_history": cleanup,
        "comparison": compare_with_previous({"disk": disk, "chrome": chrome}, previous),
        "history": history_store.recent_runs(config.output.history_top) if history_store else [],
        "alerts": [],
        "errors": _collect_errors(disk, chrome, cleanup),
        "artifacts": {},
    }
    payload["alerts"] = build_alerts(payload, config)
    timestamp = started.astimezone().strftime("%Y%m%d-%H%M%S")
    report_dir = config.output.report_dir
    report_dir.mkdir(parents=True, exist_ok=True)
    if config.output.generate_csv:
        payload["artifacts"]["csv"] = f"disk-chrome-monitor-{timestamp}-large-files.csv"
    if config.output.generate_json:
        payload["artifacts"]["json"] = f"disk-chrome-monitor-{timestamp}.json"
    if config.output.generate_html:
        payload["artifacts"]["html"] = f"disk-chrome-monitor-{timestamp}.html"
    finished = datetime.now(timezone.utc)
    payload["execution"]["finished_at"] = finished.isoformat()
    payload["execution"]["duration_ms"] = int((time.perf_counter() - started_clock) * 1000)
    if config.output.generate_csv:
        csv_path = report_dir / payload["artifacts"]["csv"]
        write_large_files_csv(payload, csv_path)
    if config.output.generate_json:
        json_path = report_dir / payload["artifacts"]["json"]
        write_json(payload, json_path)
    if config.output.generate_html:
        html_path = report_dir / payload["artifacts"]["html"]
        html_payload = _privacy_payload(payload, config)
        write_html(html_payload, html_path, config.output.html_top, config.output.theme)
    if history_store:
        history_store.save(payload)
        history_store.prune_older_than(config.history.retention_days)
        history_store.close()
    return payload


def _progress(message: str, silent: bool) -> None:
    if not silent:
        print(message, flush=True)


def _collect_errors(disk: dict[str, Any], chrome: dict[str, Any], cleanup: dict[str, Any]) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    for root in disk.get("roots", []):
        for error in root.get("errors", []):
            errors.append({"component": "disk", **error})
    for error in chrome.get("errors", []):
        errors.append({"component": "chrome", **error})
    for profile in chrome.get("profiles", []):
        for error in profile.get("errors", []):
            errors.append({"component": f"chrome:{profile.get('name', '')}", **error})
    for report in chrome.get("quota_reports", []):
        for error in report.get("errors", []):
            errors.append({"component": "quota", **error})
    for error in chrome.get("quota_collection", {}).get("errors", []):
        errors.append({"component": "quota_collection", **error})
    for invalid in cleanup.get("invalid", []):
        errors.append({"component": "cleanup_jsonl", "path": invalid.get("source"), "operation": "read_jsonl", "kind": "invalid_json", "message": invalid.get("error", "invalid JSON")})
    return errors


def _privacy_payload(payload: dict[str, Any], config: MonitorConfig) -> dict[str, Any]:
    if not config.privacy.mask_user_name_in_html:
        return payload
    value = deepcopy(payload)
    username = Path.home().name
    _replace_recursive(value, username, "<usuario>")
    return value


def _replace_recursive(value: Any, old: str, new: str) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, str):
                value[key] = item.replace(old, new)
            else:
                _replace_recursive(item, old, new)
    elif isinstance(value, list):
        for item in value:
            _replace_recursive(item, old, new)
