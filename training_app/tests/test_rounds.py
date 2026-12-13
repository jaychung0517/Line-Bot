"""No network or secrets: verify durable training rounds on SQLite."""
import random
import sys
import tempfile
import unittest
from unittest import mock
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from storage import RecordStore, training_db_error_label
from rounds import STAGE1, case_key, latest_round, start_round, mark_viewed


def sample_rows(n=326):
    result = []
    for i in range(n):
        result.append({
            "dataset_sha": f"{(i // 50) + 1:064x}",
            "chart_id": f"CH_{i + 1:04}",
            "case_class": "success",
            "split": "TRAIN",
        })
    return result


class TrainingRoundsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "training.db"

    def tearDown(self):
        self.tmp.cleanup()

    def connect(self):
        return RecordStore(self.path)

    def test_empty_stage1_never_makes_200_phantom_cases(self):
        with self.connect() as con:
            selection = start_round(con, "local", STAGE1,
                                    sample_rows(6), rng=random.Random(8))
        self.assertEqual(selection["count"], 6)
        with self.connect() as con:
            state = latest_round(con, "local")
        self.assertEqual(len(state["items"]), 6)

    def test_reopen_cross_device_and_preserve_legacy_records(self):
        with self.connect() as con:
            con.execute(
                """INSERT INTO practice_views
                (reviewer,dataset_sha,mode,chart_id,viewed_utc)
                VALUES (?,?,?,?,?)""",
                ("local", "a"*64, STAGE1, "CH_0001", "2026-11-19"),
            )
            round1 = start_round(con, "local", STAGE1,
                                 sample_rows(6), rng=random.Random(5))
        with self.connect() as con:
            first = latest_round(con, "local")
            case = first["items"][0]
            self.assertTrue(mark_viewed(
                con, "local", round1["round_no"], case["dataset_sha"], case["chart_id"]))
        with self.connect() as con:
            state = latest_round(con, "local")
            old = con.execute(
                "SELECT COUNT(*) FROM practice_views WHERE reviewer=?",
                ("local",)).fetchone()[0]
        self.assertEqual(old, 1)
        self.assertEqual(sum(bool(x["viewed_utc"]) for x in state["items"]), 1)

    def test_new_round_selects_no_duplicate_and_at_most_200(self):
        sample = sample_rows()
        with self.connect() as con:
            r = start_round(con, "local", STAGE1, sample, rng=random.Random(42))
            latest = latest_round(con, "local")
        self.assertEqual(r["count"], 200)
        self.assertEqual(len(latest["items"]), 200)
        self.assertEqual(len({(x["dataset_sha"], x["chart_id"]) for x in latest["items"]}), 200)

    def test_untested_cases_first_next_round(self):
        sample = sample_rows(260)
        with self.connect() as con:
            r1 = start_round(con, "local", STAGE1, sample, rng=random.Random(1))
            first = latest_round(con, "local")
            for x in first["items"]:
                mark_viewed(con, "local", r1["round_no"], x["dataset_sha"], x["chart_id"])
            r2 = start_round(con, "local", STAGE1, sample, rng=random.Random(2))
            second = latest_round(con, "local")
        self.assertEqual(r2["round_no"], 2)
        old = {(x["dataset_sha"], x["chart_id"]) for x in first["items"]}
        new = {(x["dataset_sha"], x["chart_id"]) for x in second["items"]}
        self.assertEqual(len(new - old), 60)
        self.assertEqual(len(new & old), 140)

    def test_bad_eligibility_rejected_before_writing(self):
        rows = sample_rows(5)
        rows[1]["split"] = "VALIDATION"
        with self.connect() as con:
            with self.assertRaises(ValueError):
                start_round(con, "local", STAGE1, rows)
            self.assertIsNone(latest_round(con, "local"))

    def test_success_pool_only_and_no_score_leak(self):
        rows = sample_rows(3)
        rows[2]["case_class"] = "failure"
        with self.connect() as con:
            with self.assertRaises(ValueError):
                start_round(con, "local", STAGE1, rows)
            self.assertIsNone(latest_round(con, "local"))

    def test_replaying_same_6_does_not_erase_round_history(self):
        rows = sample_rows(6)
        with self.connect() as con:
            r1 = start_round(con, "local", STAGE1, rows)
            first = latest_round(con, "local")
            for x in first["items"]:
                mark_viewed(con, "local", r1["round_no"], x["dataset_sha"], x["chart_id"])
            r2 = start_round(con, "local", STAGE1, rows)
            historical = con.execute(
                "SELECT COUNT(*) FROM training_round_items WHERE reviewer=?",
                ("local",)).fetchone()[0]
            finished_first = con.execute(
                """SELECT COUNT(*) FROM training_round_items
                WHERE round_no=? AND viewed_utc<>''""", (r1["round_no"],)
            ).fetchone()[0]
        self.assertEqual(r2["count"], 6)
        self.assertEqual(historical, 12)
        self.assertEqual(finished_first, 6)

    def test_cannot_repeat_single_item_within_round(self):
        rows = sample_rows(5)
        rows[-1] = dict(rows[0])
        with self.connect() as con:
            with self.assertRaises(ValueError):
                start_round(con, "local", STAGE1, rows)



class SafePostgresMigrationTests(unittest.TestCase):
    def test_postgres_connection_does_not_create_tables_or_indexes_on_rerun(self):
        queries = []
        class FakeConn:
            def execute(self, sql, params=()):
                queries.append(sql)
                return self
            def commit(self):
                pass
            def rollback(self):
                pass
            def close(self):
                pass
        fake_module = types.SimpleNamespace(
            connect=lambda url, connect_timeout=8: FakeConn()
        )
        with mock.patch.dict(sys.modules, {"psycopg": fake_module}):
            with RecordStore("/tmp/not-used.db", "postgresql://fake-user:password@db.invalid/db") as con:
                self.assertEqual(con.database_url.startswith("postgresql://"), True)
        self.assertEqual(queries, [])

    def test_safe_sqlstate_diagnostics_do_not_show_credentials(self):
        class FakePgError(Exception):
            sqlstate = "42P01"
        self.assertIn("42P01", training_db_error_label(FakePgError("password secret 123")))
        self.assertNotIn("secret", training_db_error_label(FakePgError("password secret 123")))
        class ForbiddenError(Exception):
            sqlstate = "42501"
        self.assertIn("42501", training_db_error_label(ForbiddenError("password secret")))


if __name__ == "__main__":
    unittest.main()
