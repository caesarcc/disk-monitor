from __future__ import annotations

import csv
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def write_large_files_csv(payload: dict[str, Any], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(
            stream,
            fieldnames=["nome_arquivo", "tamanho_gb", "ultima_modificacao", "pasta", "nome_completo"],
        )
        writer.writeheader()
        for root in payload.get("disk", {}).get("roots", []):
            for item in root.get("large_files", []):
                mtime = item.get("mtime_unix")
                writer.writerow(
                    {
                        "nome_arquivo": item.get("name", ""),
                        "tamanho_gb": f"{item.get('size_bytes', 0) / 1024**3:.6f}",
                        "ultima_modificacao": _iso(mtime),
                        "pasta": item.get("parent", ""),
                        "nome_completo": item.get("path", ""),
                    }
                )


def _iso(value: int | None) -> str:
    if value is None:
        return ""
    return datetime.fromtimestamp(value, timezone.utc).isoformat()
