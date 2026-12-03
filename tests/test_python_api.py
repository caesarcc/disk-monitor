import pathlib
import tempfile
import unittest


try:
    from disk_chrome_monitor import scan_roots
except ImportError:
    scan_roots = None


@unittest.skipIf(scan_roots is None, "native PyO3 extension is not built")
class PythonApiTests(unittest.TestCase):
    def test_scan_roots_returns_contract_dict(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            (root / "large.bin").write_bytes(b"1234567890")
            result = scan_roots(
                paths=[root],
                large_file_threshold_bytes=10,
                small_file_threshold_bytes=5,
                min_small_files=1,
                exclude_directory_names=[],
            )
        self.assertIn("roots", result)
        self.assertEqual(result["roots"][0]["files_count"], 1)
        self.assertEqual(len(result["roots"][0]["large_files"]), 1)

    def test_follow_symlinks_is_rejected(self):
        with self.assertRaises(ValueError):
            scan_roots(paths=[], follow_symlinks=True)

    def test_unicode_path_is_preserved(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory) / "pasta-á"
            root.mkdir()
            file_path = root / "arquivo-ç.txt"
            file_path.write_bytes(b"unicode")
            result = scan_roots(paths=[root], exclude_directory_names=[])
        self.assertEqual(result["roots"][0]["files_count"], 1)
        self.assertIn("pasta-á", result["roots"][0]["directories"][0]["path"])

    def test_tree_with_many_files_is_counted(self):
        with tempfile.TemporaryDirectory() as directory:
            root = pathlib.Path(directory)
            for index in range(250):
                (root / f"arquivo-{index:03d}.txt").write_bytes(b"x")
            result = scan_roots(
                paths=[root],
                small_file_threshold_bytes=2,
                min_small_files=100,
                exclude_directory_names=[],
            )
        self.assertEqual(result["roots"][0]["files_count"], 250)
        self.assertEqual(result["roots"][0]["small_file_folders"][0]["small_file_count"], 250)

    def test_scan_chrome_profiles_and_quota_report(self):
        from disk_chrome_monitor import scan_chrome

        fixture = pathlib.Path(__file__).resolve().parents[1] / "fixtures" / "quota-internals" / "minimal-anonymized.html"
        with tempfile.TemporaryDirectory() as directory:
            user_data = pathlib.Path(directory)
            (user_data / "Default" / "Cache").mkdir(parents=True)
            (user_data / "Profile 1" / "IndexedDB").mkdir(parents=True)
            (user_data / "Other Directory").mkdir()
            (user_data / "Default" / "Cache" / "entry.bin").write_bytes(b"cache")
            result = scan_chrome(user_data_dir=user_data, quota_reports=[fixture])
        self.assertEqual([profile["name"] for profile in result["profiles"]], ["Default", "Profile 1"])
        self.assertEqual(result["profiles"][0]["directories"][0]["category"], "Cache")
        self.assertEqual(result["quota_reports"][0]["origins"][0]["usage_bytes"], 1_572_864)

    def test_scan_edge_profiles_and_cache_timestamps(self):
        from disk_chrome_monitor import scan_edge

        with tempfile.TemporaryDirectory() as directory:
            user_data = pathlib.Path(directory)
            cache = user_data / "Default" / "Cache"
            cache.mkdir(parents=True)
            (cache / "entry.bin").write_bytes(b"edge-cache")
            result = scan_edge(user_data_dir=user_data)

        self.assertEqual(result["browser"], "edge")
        self.assertEqual([profile["name"] for profile in result["profiles"]], ["Default"])
        cache_record = next(item for item in result["profiles"][0]["directories"] if item["relative_path"] == "Cache")
        self.assertEqual(cache_record["bytes_total"], len(b"edge-cache"))
        self.assertIn("last_accessed_unix", cache_record)
        self.assertIn("last_modified_unix", cache_record)


if __name__ == "__main__":
    unittest.main()
