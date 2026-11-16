"""Offline tests for durable-record SQL contract; no network or real credentials."""
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from storage import RecordStore


class RecordStoreTests(unittest.TestCase):
    def test_local_progress_and_unique_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            dbfile = Path(tmp) / "training.sqlite3"
            with RecordStore(dbfile) as db:
                sql = """INSERT INTO decisions
                    (reviewer,dataset_sha,mode,chart_id,choice,success,median_r,answered_utc)
                    VALUES(?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING"""
                params = ("local", "sha-test", "實戰驗收｜匿名混合", "CH_0001",
                          "BUY", 1, 2.1, "2026-11-16T00:00:00+00:00")
                db.execute(sql, params)
                db.execute(sql, params)
                db.execute("""INSERT INTO practice_views
                    (reviewer,dataset_sha,mode,chart_id,viewed_utc)
                    VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING""",
                    ("local", "sha-test", "第一階段｜成功組", "CH_0002", "timestamp"))
            with RecordStore(dbfile) as db:
                row = db.execute("SELECT choice,success FROM decisions WHERE chart_id=?",
                                 ("CH_0001",)).fetchall()
                progress = db.execute("SELECT COUNT(*) FROM practice_views").fetchone()[0]
            self.assertEqual(row, [("BUY", 1)])
            self.assertEqual(progress, 1)

    def test_invalid_postgres_dsn_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "local.sqlite3"
            with self.assertRaisesRegex(ValueError, "PostgreSQL"):
                with RecordStore(path, "sqlite://mistake"):
                    pass
            self.assertFalse(path.exists())

    def test_sqlite_rollback_on_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "record.sqlite3"
            with self.assertRaises(RuntimeError):
                with RecordStore(path) as db:
                    db.execute("""INSERT INTO practice_views
                        (reviewer,dataset_sha,mode,chart_id,viewed_utc)
                        VALUES(?,?,?,?,?)""",
                        ("local", "sha", "first", "CH_0001", "timestamp"))
                    raise RuntimeError("simulate failed page")
            with sqlite3.connect(path) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM practice_views").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
