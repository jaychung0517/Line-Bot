"""Offline smoke tests for reusable PostgreSQL connections and UI fragment shape.

No Supabase/Streamlit secrets or network access required.
"""
import ast
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from storage import RecordStore

ROOT = Path(__file__).resolve().parents[1]


class FakeConnection:
    def __init__(self):
        self.sql = []
    def execute(self, statement, params=()):
        self.sql.append((statement, params))
        return self


class FakeBorrow:
    def __init__(self, pool):
        self.pool = pool
        self.conn = FakeConnection()
    def __enter__(self):
        self.pool.borrowed += 1
        return self.conn
    def __exit__(self, exc_type, exc, tb):
        self.pool.released += 1
        self.pool.last_exception = exc_type


class FakePool:
    def __init__(self):
        self.borrowed = 0
        self.released = 0
        self.last_exception = None
    def connection(self):
        return FakeBorrow(self)


class PooledRecordStoreTests(unittest.TestCase):
    URL = "postgresql://example.invalid/private"

    def test_pool_checkout_reuse_return_without_closing(self):
        pool = FakePool()
        for i in range(3):
            with RecordStore("/tmp/unused.db", self.URL, pool=pool) as db:
                db.execute("SELECT ? AS test", (i,))
                self.assertEqual(
                    db.conn.sql[-1], ("SELECT %s AS test", (i,)))
                self.assertEqual(len(db.conn.sql), 1)  # no CREATE DDL
        self.assertEqual(pool.borrowed, 3)
        self.assertEqual(pool.released, 3)
        self.assertIsNone(pool.last_exception)

    def test_failure_returns_connection_with_error_for_rollback(self):
        pool = FakePool()
        with self.assertRaisesRegex(ValueError, "intentional"):
            with RecordStore("/tmp/unused.db", self.URL, pool=pool) as db:
                raise ValueError("intentional")
        self.assertEqual(pool.borrowed, 1)
        self.assertEqual(pool.released, 1)
        self.assertIs(pool.last_exception, ValueError)

    def test_no_implicit_sqlite_fallback_after_postgres_failure(self):
        class FailingPool:
            def connection(self):
                raise ConnectionError("database unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "no_fallback.sqlite3"
            with self.assertRaises(ConnectionError):
                with RecordStore(path, self.URL, pool=FailingPool()):
                    pass
            self.assertFalse(path.exists())


class FragmentStructureTests(unittest.TestCase):
    def setUp(self):
        self.source = (ROOT / "train_page.py").read_text(encoding="utf-8")
        self.tree = ast.parse(self.source)
        self.functions = {
            node.name: node for node in self.tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }

    def test_training_area_is_a_st_fragment(self):
        render = self.functions["render_training"]
        self.assertTrue(any(
            isinstance(dec, ast.Attribute)
            and isinstance(dec.value, ast.Name)
            and dec.value.id == "st"
            and dec.attr == "fragment"
            for dec in render.decorator_list
        ))
        self.assertEqual(
            sum(isinstance(x, ast.Expr) and isinstance(x.value, ast.Call)
                and isinstance(x.value.func, ast.Name)
                and x.value.func.id == "render_training"
                for x in self.tree.body), 1)

    def test_stage1_uses_widget_callbacks_not_two_full_reruns(self):
        render = self.functions["render_training"]
        callbacks = {
            kw.value.id for node in ast.walk(render)
            if isinstance(node, ast.Call)
            for kw in node.keywords
            if kw.arg == "on_click" and isinstance(kw.value, ast.Name)
        }
        self.assertTrue(
            {"set_reveal_for_stage1", "complete_stage1_question"}.issubset(callbacks))
        self.assertIn("on_click=complete_stage1_question", self.source)
        self.assertIn("st.session_state[\"reveal_id\"] = key", self.source)

    def test_no_answer_image_exposed_by_background_prefetch(self):
        self.assertIn("prefetch_image(storage_url, storage_key, storage_bucket, active, \"reveal\")",
                      self.source)
        self.assertIn("image_bytes, image_cache_hit = storage_image(", self.source)
        # V2 live-render source: reveal is only rendered into the server cache.
        self.assertIn("live_renderer.prefetch(active, \"reveal\")", self.source)
        self.assertIn("image_bytes, image_cache_hit = live_renderer.get(active, view)", self.source)
        self.assertNotIn("st.image(live_renderer.prefetch(", self.source)
        self.assertNotIn("st.image(prefetch_image(", self.source)
        self.assertNotIn("st.session_state[\"reveal_png\"]", self.source)

    def test_source_and_database_backout_flags_are_available(self):
        self.assertIn("TRAINER_DB_POOL_ENABLED", self.source)
        self.assertIn("TRAINER_PREFETCH_ENABLED", self.source)
        self.assertIn("TRAINER_PERF_DIAGNOSTICS", self.source)


if __name__ == "__main__":
    unittest.main()
