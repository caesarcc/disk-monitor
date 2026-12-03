"""Run a local, read-only Phase 3 Chrome scan.

Usage:
    python examples/phase3_chrome.py --user-data-dir "C:\\Chrome\\User Data" --quota-report "C:\\path\\Quota Internals.html"
    python examples/phase3_chrome.py
"""

from __future__ import annotations

import json
import argparse
from pathlib import Path

from disk_chrome_monitor import scan_chrome


parser = argparse.ArgumentParser()
parser.add_argument("--user-data-dir", type=Path)
parser.add_argument("--quota-report", action="append", type=Path, default=[])
args = parser.parse_args()
result = scan_chrome(user_data_dir=args.user_data_dir, quota_reports=args.quota_report)

print("Diretório User Data:", result["user_data_dir"])
print("Perfis encontrados:", len(result["profiles"]))
for profile in result["profiles"]:
    print(
        f"- {profile['name']}: {profile['bytes_total']} bytes, "
        f"{profile['files_count']} arquivos"
    )
    for directory in profile["directories"][:5]:
        print(
            f"  {directory['relative_path']}: {directory['bytes_total']} bytes "
            f"[{directory['category'] or 'outro'}]"
        )

for report in result["quota_reports"]:
    print(
        f"Quota {report['path']}: {len(report['origins'])} origens, "
        f"{report['unparsed_records']} registros parcialmente interpretados"
    )

if result["errors"]:
    print("Erros de detecção:")
    print(json.dumps(result["errors"], ensure_ascii=False, indent=2))
