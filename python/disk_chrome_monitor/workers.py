"""Isolated workers for the independent disk and Chrome scans."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import scan_chrome, scan_edge, scan_roots
from .cdp import collect_quota_reports
from .config import ChromeConfig, EdgeConfig, ScanConfig


def scan_disk_worker(config: ScanConfig, path: Path) -> dict[str, Any]:
    return scan_roots(
        paths=[path],
        large_file_threshold_bytes=config.large_file_threshold_bytes,
        small_file_threshold_bytes=config.small_file_threshold_bytes,
        min_small_files=config.min_small_files,
        exclude_directory_names=config.exclude,
        follow_symlinks=config.follow_symlinks,
        progress=False,
    )


def scan_chrome_worker(config: ChromeConfig) -> dict[str, Any]:
    collection = collect_quota_reports(
        cdp_url=config.cdp_url,
        fallback_dir=config.quota_fallback_dir,
        explicit_reports=config.quota_reports,
        automatic=config.auto_quota_collection,
    )
    result = scan_chrome(
        user_data_dir=config.user_data_dir,
        quota_reports=collection.paths,
    )
    result["quota_collection"] = collection.as_dict()
    return result


def scan_edge_worker(config: EdgeConfig) -> dict[str, Any]:
    return scan_edge(user_data_dir=config.user_data_dir)
