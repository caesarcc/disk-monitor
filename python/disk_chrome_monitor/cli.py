"""Command-line interface for one monitor execution."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Sequence

from . import __version__
from .application import run_monitor
from .config import _validate, load_config


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="disk-chrome-monitor")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--path", action="append", type=Path)
    parser.add_argument("--large-mb", type=int)
    parser.add_argument("--large-gb", type=float)
    parser.add_argument("--small-limit-kb", type=int)
    parser.add_argument("--min-small-files", type=int)
    parser.add_argument("--exclude", action="append")
    parser.add_argument("--chrome", dest="chrome", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--edge", dest="edge", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--chrome-user-data-dir", type=Path)
    parser.add_argument("--edge-user-data-dir", type=Path)
    parser.add_argument("--quota-report", action="append", type=Path)
    parser.add_argument("--origin-inactive-mb", type=int)
    parser.add_argument("--origin-inactive-days", type=int)
    parser.add_argument("--chrome-cdp-url")
    parser.add_argument("--quota-fallback-dir", type=Path)
    parser.add_argument("--quota-auto", dest="quota_auto", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--report-dir", type=Path)
    parser.add_argument("--log-dir", type=Path)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--csv", dest="generate_csv", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--json", dest="generate_json", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--html", dest="generate_html", action=argparse.BooleanOptionalAction, default=None)
    parser.add_argument("--theme", choices=("light", "dark"))
    parser.add_argument("--html-top", type=int)
    parser.add_argument("--top", type=int)
    parser.add_argument("--no-history", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--silent", action="store_true", help="suprime o progresso; mantém o resumo JSON")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        config = load_config(args.config)
        _apply_overrides(config, args)
        _validate(config)
        payload = run_monitor(config, silent=args.silent)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"erro: {error}", flush=True)
        return 2
    summary = {
        "run_id": payload["execution"]["run_id"],
        "status": payload["execution"]["status"],
        "duration_ms": payload["execution"]["duration_ms"],
        "roots": len(payload.get("disk", {}).get("roots", [])),
        "chrome_profiles": len(payload.get("chrome", {}).get("profiles", [])),
        "alerts": len(payload.get("alerts", [])),
        "errors": len(payload.get("errors", [])),
        "artifacts": payload.get("artifacts", {}),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.verbose and payload.get("errors"):
        print(json.dumps(payload["errors"], ensure_ascii=False, indent=2))
    return 0


def _apply_overrides(config, args) -> None:
    if args.path is not None:
        config.scan.paths = [path.resolve() for path in args.path]
    if args.large_mb is not None:
        config.scan.large_mb = args.large_mb
    if args.large_gb is not None:
        config.scan.large_gb = args.large_gb
    if args.small_limit_kb is not None:
        config.scan.small_limit_kb = args.small_limit_kb
    if args.min_small_files is not None:
        config.scan.min_small_files = args.min_small_files
    if args.exclude is not None:
        config.scan.exclude = args.exclude
    if args.chrome is not None:
        config.chrome.enabled = args.chrome
    if args.edge is not None:
        config.edge.enabled = args.edge
    if args.chrome_user_data_dir is not None:
        config.chrome.user_data_dir = args.chrome_user_data_dir.resolve()
    if args.edge_user_data_dir is not None:
        config.edge.user_data_dir = args.edge_user_data_dir.resolve()
    if args.quota_report is not None:
        config.chrome.quota_reports = [path.resolve() for path in args.quota_report]
    if args.origin_inactive_mb is not None:
        config.chrome.origin_inactive_mb = args.origin_inactive_mb
    if args.origin_inactive_days is not None:
        config.chrome.origin_inactive_days = args.origin_inactive_days
    if args.chrome_cdp_url is not None:
        config.chrome.cdp_url = args.chrome_cdp_url
    if args.quota_fallback_dir is not None:
        config.chrome.quota_fallback_dir = args.quota_fallback_dir.resolve()
    if args.quota_auto is not None:
        config.chrome.auto_quota_collection = args.quota_auto
    if args.report_dir is not None:
        config.output.report_dir = args.report_dir.resolve()
    if args.log_dir is not None:
        config.output.log_dir = args.log_dir.resolve()
        if config.history.cleanup_dir == Path("logs"):
            config.history.cleanup_dir = config.output.log_dir
    if args.database is not None:
        config.history.database = args.database.resolve()
    if args.generate_csv is not None:
        config.output.generate_csv = args.generate_csv
    if args.generate_json is not None:
        config.output.generate_json = args.generate_json
    if args.generate_html is not None:
        config.output.generate_html = args.generate_html
    if args.html_top is not None:
        config.output.html_top = args.html_top
    if args.theme is not None:
        config.output.theme = args.theme
    if args.top is not None:
        config.output.history_top = args.top
    if args.no_history:
        config.history.enabled = False

