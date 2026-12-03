"""Public Python API for Disk & Chrome Monitor."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Iterable

__version__ = "1.4.0"

DEFAULT_LARGE_FILE_THRESHOLD_BYTES = 200 * 1024 * 1024
DEFAULT_SMALL_FILE_THRESHOLD_BYTES = 500 * 1024
DEFAULT_MIN_SMALL_FILES = 1000
DEFAULT_EXCLUDED_DIRECTORY_NAMES = (".git", "node_modules", "__pycache__")


def scan_roots(
    paths: Iterable[str | os.PathLike[str]] | None = None,
    *,
    large_file_threshold_bytes: int = DEFAULT_LARGE_FILE_THRESHOLD_BYTES,
    small_file_threshold_bytes: int = DEFAULT_SMALL_FILE_THRESHOLD_BYTES,
    min_small_files: int = DEFAULT_MIN_SMALL_FILES,
    exclude_directory_names: Iterable[str] = DEFAULT_EXCLUDED_DIRECTORY_NAMES,
    follow_symlinks: bool = False,
    progress: bool = False,
) -> dict[str, Any]:
    """Scan filesystem roots without reading or modifying monitored files.

    The result is a dictionary matching ``docs/contratos-fase-0.md``. An
    empty ``paths`` value means the current user's home directory.
    """

    selected_paths = [os.fspath(path) for path in paths] if paths else [str(Path.home())]
    if any(
        value < 0
        for value in (
            large_file_threshold_bytes,
            small_file_threshold_bytes,
            min_small_files,
        )
    ):
        raise ValueError("scan thresholds must be non-negative")
    if follow_symlinks:
        raise ValueError("follow_symlinks must remain false in the first version")

    # Import lazily so documentation, configuration and Python-only tests can
    # use the package before the native extension has been built.
    from . import _engine

    result_json = _engine.scan_roots_json(
        selected_paths,
        large_file_threshold_bytes,
        small_file_threshold_bytes,
        min_small_files,
        list(exclude_directory_names),
        follow_symlinks,
        progress,
    )
    return json.loads(result_json)


def scan_chrome(
    *,
    user_data_dir: str | os.PathLike[str] | None = None,
    quota_reports: Iterable[str | os.PathLike[str]] = (),
) -> dict[str, Any]:
    """Scan Chrome profiles and optional quota-internals HTML exports."""

    from . import _engine

    selected_dir = os.fspath(user_data_dir) if user_data_dir is not None else None
    reports = [os.fspath(report) for report in quota_reports]
    result_json = _engine.scan_chrome_json(selected_dir, reports)
    return json.loads(result_json)


def scan_edge(
    *,
    user_data_dir: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Scan Microsoft Edge profiles and their filesystem metadata."""

    from . import _engine

    selected_dir = os.fspath(user_data_dir) if user_data_dir is not None else None
    result_json = _engine.scan_edge_json(selected_dir)
    return json.loads(result_json)


__all__ = ["scan_chrome", "scan_edge", "scan_roots"]
