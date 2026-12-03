import html.parser
import pathlib
import sqlite3
import tomllib
import unittest


ROOT = pathlib.Path(__file__).resolve().parents[1]


class _TableParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_header = False
        self.headers = []

    def handle_starttag(self, tag, attrs):
        if tag == "th":
            self.in_header = True

    def handle_endtag(self, tag):
        if tag == "th":
            self.in_header = False

    def handle_data(self, data):
        if self.in_header and data.strip():
            self.headers.append(" ".join(data.split()))


class Phase0ContractTests(unittest.TestCase):
    def test_configuration_has_required_sections(self):
        with (ROOT / "config.example.toml").open("rb") as stream:
            config = tomllib.load(stream)
        self.assertEqual(config["scan"]["follow_symlinks"], False)
        self.assertIn("chrome", config)
        self.assertIn("history", config)
        self.assertIn("privacy", config)

    def test_anonymized_quota_fixture_has_real_table_shape(self):
        parser = _TableParser()
        parser.feed((ROOT / "fixtures/quota-internals/minimal-anonymized.html").read_text())
        self.assertEqual(
            parser.headers,
            [
                "Storage Key",
                "Bucket",
                "Usage (B)",
                "Use Count",
                "Last Accessed",
                "Last Modified",
            ],
        )
        fixture = (ROOT / "fixtures/quota-internals/minimal-anonymized.html").read_text()
        self.assertNotIn("chatgpt.com", fixture)
        self.assertNotIn("fignfifoniblkonapihmkfakmlgkbkcf", fixture)

    def test_sqlite_schema_contains_snapshot_tables(self):
        schema = (ROOT / "migrations/001_initial.sql").read_text()
        connection = sqlite3.connect(":memory:")
        connection.executescript(schema)
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }
        for table in (
            "runs",
            "root_snapshots",
            "directory_snapshots",
            "chrome_profile_snapshots",
            "chrome_origin_snapshots",
            "scan_errors",
            "alerts",
        ):
            self.assertIn(f"CREATE TABLE IF NOT EXISTS {table}", schema)
            self.assertIn(table, tables)
        connection.close()


if __name__ == "__main__":
    unittest.main()

