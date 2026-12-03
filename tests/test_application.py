import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from disk_chrome_monitor.application import run_monitor
from disk_chrome_monitor.alerts import build_alerts
from disk_chrome_monitor.config import ChromeConfig, HistoryConfig, MonitorConfig, OutputConfig, ScanConfig


class ApplicationTests(unittest.TestCase):
    def test_run_persists_history_reads_jsonl_and_generates_reports(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            monitored = base / "monitorado"
            monitored.mkdir()
            (monitored / "arquivo.txt").write_text("conteúdo", encoding="utf-8")
            logs = base / "logs"
            logs.mkdir()
            (logs / "cleanup.jsonl").write_text(
                json.dumps({"action": "review", "path": "arquivo.txt"}) + "\n" + "{invalid}\n",
                encoding="utf-8",
            )
            output = base / "reports"
            database = base / "data" / "monitor.db"
            config = MonitorConfig(
                scan=ScanConfig(paths=[monitored], large_mb=1, exclude=[]),
                chrome=ChromeConfig(enabled=False),
                output=OutputConfig(report_dir=output, generate_csv=True, generate_json=True, generate_html=True, theme="dark"),
                history=HistoryConfig(enabled=True, database=database, cleanup_dir=logs),
            )
            first = run_monitor(config)
            (monitored / "novo.txt").write_text("novo", encoding="utf-8")
            second = run_monitor(config)

            self.assertEqual(len(first["cleanup_history"]["records"]), 1)
            self.assertEqual(len(first["cleanup_history"]["invalid"]), 1)
            self.assertTrue(second["comparison"]["available"])
            self.assertTrue((output / second["artifacts"]["html"]).exists())
            self.assertTrue((output / second["artifacts"]["json"]).exists())
            self.assertTrue((output / first["artifacts"]["csv"]).exists())
            html = (output / second["artifacts"]["html"]).read_text(encoding="utf-8")
            self.assertIn("Disk &amp; Chrome", html)
            self.assertIn('data-theme="dark"', html)
            self.assertIn('id="alert-level-filter"', html)
            self.assertIn('id="alert-rule-filter"', html)
            connection = sqlite3.connect(database)
            try:
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0], 2)
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM alerts").fetchone()[0], 0)
            finally:
                connection.close()

    def test_inactive_origin_requires_minimum_usage(self):
        config = MonitorConfig(
            chrome=ChromeConfig(origin_inactive_mb=50, origin_inactive_days=1),
        )
        old_access = int(datetime.now(timezone.utc).timestamp()) - 3 * 86400
        result = {
            "chrome": {
                "profiles": [],
                "quota_reports": [{
                    "origins": [
                        {"origin": "small.example", "usage_bytes": 10 * 1024**2, "last_accessed_unix": old_access},
                        {"origin": "large.example", "usage_bytes": 100 * 1024**2, "last_accessed_unix": old_access},
                    ],
                }],
            },
            "disk": {"roots": []},
        }
        alerts = build_alerts(result, config)
        inactive = [item["subject"] for item in alerts if item["rule"] == "chrome_origin_inactive"]
        self.assertEqual(inactive, ["large.example"])


if __name__ == "__main__":
    unittest.main()
