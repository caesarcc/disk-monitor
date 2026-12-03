"""Application orchestration for one complete monitor execution."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED
from multiprocessing import get_context
import json
import platform
from pathlib import Path
import itertools
import time
from typing import Any
from uuid import uuid4

from . import __version__
from .alerts import build_alerts, compare_with_previous
from .cleanup import read_cleanup_jsonl
from .config import MonitorConfig, config_to_dict
from .history import HistoryStore
from .report.csv_report import write_large_files_csv
from .report.html_report import write_html
from .report.json_report import write_json
from .workers import scan_chrome_worker, scan_disk_worker, scan_edge_worker


def run_monitor(config: MonitorConfig, *, silent: bool = False) -> dict[str, Any]:
    started_clock = time.perf_counter()
    started = datetime.now(timezone.utc)
    run_id = uuid4().hex
    log_path = config.output.log_dir / f"disk-chrome-monitor-{run_id}.jsonl"
    _log_stage(log_path, "execução", "iniciada", silent, id_execucao=run_id)
    history_store = HistoryStore(config.history.database) if config.history.enabled else None
    previous = history_store.previous_snapshot() if history_store else None
    scan_paths = config.scan.paths or [Path.home()]
    _log_stage(log_path, "varredura_disco", "iniciada", silent, raizes=[str(path) for path in scan_paths])
    tasks = {}
    task_started = {}
    worker_count = len(scan_paths) + int(config.chrome.enabled) + int(config.edge.enabled)
    with ProcessPoolExecutor(max_workers=max(1, worker_count), mp_context=get_context("spawn")) as executor:
        for index, path in enumerate(scan_paths, start=1):
            label = f"Disco {index:02d}"
            task_started[label] = time.perf_counter()
            tasks[executor.submit(scan_disk_worker, config.scan, path)] = ("disk", index, label)
        if config.chrome.enabled:
            task_started["Chrome"] = time.perf_counter()
            _log_stage(log_path, "varredura_chrome", "iniciada", silent)
            tasks[executor.submit(scan_chrome_worker, config.chrome)] = ("chrome", None, "Chrome")
        if config.edge.enabled:
            task_started["Edge"] = time.perf_counter()
            _log_stage(log_path, "varredura_edge", "iniciada", silent)
            tasks[executor.submit(scan_edge_worker, config.edge)] = ("edge", None, "Edge")
        disk = None
        chrome = None
        edge = None
        disk_parts = {}
        pending = set(tasks)
        spinner = itertools.cycle("|/-\\")
        while pending:
            completed, pending = wait(pending, timeout=0.12, return_when=FIRST_COMPLETED)
            if not completed and not silent:
                labels = ", ".join(tasks[future][2] for future in pending)
                print(f"\r\x1b[2K[{next(spinner)}] Aguardando varredura ({labels}).", end="", flush=True)
                continue
            if not silent:
                print("\r\x1b[2K", end="", flush=True)
            for future in completed:
                component, index, label = tasks[future]
                result = future.result()
                elapsed_ms = int((time.perf_counter() - task_started[label]) * 1000)
                if component == "disk":
                    disk_parts[index] = result
                    _log_stage(log_path, f"{label.lower().replace(' ', '_')}", "concluída", silent, duracao_ms=elapsed_ms,
                               arquivos=sum(root.get("files_count", 0) for root in result.get("roots", [])),
                               pastas=sum(root.get("directories_count", 0) for root in result.get("roots", [])),
                               erros=len(result.get("errors", [])))
                else:
                    if component == "chrome":
                        chrome = result
                        _log_stage(log_path, "varredura_chrome", "concluída", silent, duracao_ms=elapsed_ms,
                                   perfis=len(chrome.get("profiles", [])),
                                   relatorios_quota=len(chrome.get("quota_reports", [])))
                    else:
                        edge = result
                        _log_stage(log_path, "varredura_edge", "concluída", silent, duracao_ms=elapsed_ms,
                                   perfis=len(edge.get("profiles", [])))
    disk = _merge_disk_results(disk_parts)
    cancelled = bool(disk.get("cancelled"))
    if chrome is None:
        chrome = {"user_data_dir": None, "profiles": [], "quota_reports": [], "errors": [],
                  "quota_collection": {"source": "disabled", "paths": [], "errors": [], "cdp_url": None}}
    if edge is None:
        edge = {"browser": "edge", "user_data_dir": None, "profiles": [], "quota_reports": [], "errors": []}
    _log_stage(log_path, "leitura_jsonl", "iniciada", silent)
    cleanup = read_cleanup_jsonl(config.history.cleanup_dir) if config.history.read_cleanup_jsonl else {"directory": str(config.history.cleanup_dir), "files_read": 0, "records": [], "invalid": []}
    _log_stage(log_path, "leitura_jsonl", "concluída", silent, arquivos_lidos=cleanup.get("files_read", 0))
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
        "edge": edge,
        "cleanup_history": cleanup,
        "comparison": compare_with_previous({"disk": disk, "chrome": chrome}, previous),
        "history": history_store.recent_runs(config.output.history_top) if history_store else [],
        "alerts": [],
        "errors": _collect_errors(disk, chrome, edge, cleanup),
        "artifacts": {},
    }
    _log_stage(log_path, "alertas_comparacao", "iniciada", silent)
    payload["alerts"] = build_alerts(payload, config)
    _log_stage(log_path, "alertas_comparacao", "concluída", silent, alertas=len(payload["alerts"]))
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
        _log_stage(log_path, "geracao_csv", "iniciada", silent)
        csv_path = report_dir / payload["artifacts"]["csv"]
        write_large_files_csv(payload, csv_path)
        _log_stage(log_path, "geracao_csv", "concluída", silent, arquivo=str(csv_path))
    if config.output.generate_json:
        _log_stage(log_path, "geracao_json", "iniciada", silent)
        json_path = report_dir / payload["artifacts"]["json"]
        write_json(payload, json_path)
        _log_stage(log_path, "geracao_json", "concluída", silent, arquivo=str(json_path))
    if config.output.generate_html:
        _log_stage(log_path, "geracao_html", "iniciada", silent)
        html_path = report_dir / payload["artifacts"]["html"]
        html_payload = _privacy_payload(payload, config)
        write_html(html_payload, html_path, config.output.html_top, config.output.theme)
        _log_stage(log_path, "geracao_html", "concluída", silent, arquivo=str(html_path))
    if history_store:
        _log_stage(log_path, "banco_sqlite", "iniciada", silent)
        history_store.save(payload)
        history_store.prune_older_than(config.history.retention_days)
        history_store.close()
        _log_stage(log_path, "banco_sqlite", "concluída", silent)
    _log_stage(log_path, "execução", "concluída", silent, estado=payload["execution"]["status"],
               duracao_ms=payload["execution"]["duration_ms"])
    return payload


def _log_stage(path: Path, stage: str, event: str, silent: bool, **details: Any) -> None:
    record = {"timestamp": datetime.now(timezone.utc).isoformat(), "stage": stage,
              "event": event, **details}
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
    if not silent:
        print(f"[{record['timestamp']}] {stage}: {event}", flush=True)


def _merge_disk_results(parts: dict[int, dict[str, Any]]) -> dict[str, Any]:
    roots = []
    errors = []
    cancelled = False
    for index in sorted(parts):
        result = parts[index]
        roots.extend(result.get("roots", []))
        errors.extend(result.get("errors", []))
        cancelled = cancelled or bool(result.get("cancelled"))
    return {"roots": roots, "errors": errors, "cancelled": cancelled}


def _collect_errors(disk: dict[str, Any], chrome: dict[str, Any], edge: dict[str, Any], cleanup: dict[str, Any]) -> list[dict[str, Any]]:
    errors: list[dict[str, Any]] = []
    for root in disk.get("roots", []):
        for error in root.get("errors", []):
            errors.append({"component": "disk", **error})
    for error in chrome.get("errors", []):
        errors.append({"component": "chrome", **error})
    for error in edge.get("errors", []):
        errors.append({"component": "edge", **error})
    for profile in edge.get("profiles", []):
        for error in profile.get("errors", []):
            errors.append({"component": f"edge:{profile.get('name', '')}", **error})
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
