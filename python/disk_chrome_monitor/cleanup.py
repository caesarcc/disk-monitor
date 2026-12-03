"""Read-only import of cleanup JSONL history."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def read_cleanup_jsonl(directory: Path) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    invalid: list[dict[str, Any]] = []
    files = sorted(directory.glob("*.jsonl"), key=lambda path: path.name)
    for path in files:
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as error:
            invalid.append({"source": str(path), "line": 0, "error": str(error)})
            continue
        for line_number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            source = f"{path}:{line_number}"
            try:
                value = json.loads(line)
            except json.JSONDecodeError as error:
                invalid.append({"source": source, "error": error.msg})
                continue
            if isinstance(value, dict):
                value = dict(value)
                value["source"] = source
            else:
                value = {"value": value, "source": source}
            records.append(value)
    return {
        "directory": str(directory),
        "files_read": len(files),
        "records": records,
        "invalid": invalid,
    }
