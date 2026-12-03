import tempfile
import unittest
from pathlib import Path

from disk_chrome_monitor.cdp import collect_quota_reports


class CdpFallbackTests(unittest.TestCase):
    def test_uses_latest_local_fallback_when_cdp_is_unavailable(self):
        with tempfile.TemporaryDirectory() as directory:
            fallback = Path(directory) / "quota-reports"
            fallback.mkdir()
            report = fallback / "quota-internals-20260101-120000.html"
            report.write_text("<html></html>", encoding="utf-8")
            result = collect_quota_reports(
                cdp_url="http://127.0.0.1:1",
                fallback_dir=fallback,
                explicit_reports=[],
                automatic=True,
            )
        self.assertEqual(result.source, "cached/previous")
        self.assertEqual(result.paths, [report])
        self.assertEqual(result.errors[0]["kind"], "unavailable")


if __name__ == "__main__":
    unittest.main()
