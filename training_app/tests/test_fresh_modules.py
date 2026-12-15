"""Streamlit Cloud 更新程式後，記憶體裡的舊 sim 模組要丟掉重載。"""
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fresh_modules import drop_stale


class DropStaleTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.pkg = self.root / "fakepkg_fresh"
        self.pkg.mkdir()
        (self.pkg / "__init__.py").write_text("import time\nLOADED_AT = time.time()\n", encoding="utf-8")
        (self.pkg / "a.py").write_text("X = 1\n", encoding="utf-8")
        past = time.time() - 100
        for p in self.pkg.glob("*.py"):
            os.utime(p, (past, past))
        sys.path.insert(0, str(self.root))
        import fakepkg_fresh.a  # noqa: F401

    def tearDown(self):
        sys.path.remove(str(self.root))
        for m in [m for m in sys.modules if m.startswith("fakepkg_fresh")]:
            del sys.modules[m]

    def test_unchanged_files_keep_modules(self):
        self.assertFalse(drop_stale("fakepkg_fresh", self.pkg))
        self.assertIn("fakepkg_fresh.a", sys.modules)

    def test_updated_file_reloads_package(self):
        (self.pkg / "a.py").write_text("X = 2\n", encoding="utf-8")
        future = time.time() + 5
        os.utime(self.pkg / "a.py", (future, future))
        self.assertTrue(drop_stale("fakepkg_fresh", self.pkg))
        self.assertNotIn("fakepkg_fresh", sys.modules)
        self.assertNotIn("fakepkg_fresh.a", sys.modules)
        import fakepkg_fresh.a
        self.assertEqual(fakepkg_fresh.a.X, 2)

    def test_package_loaded_before_marker_existed_is_stale(self):
        del sys.modules["fakepkg_fresh"].LOADED_AT
        self.assertTrue(drop_stale("fakepkg_fresh", self.pkg))

    def test_not_loaded_does_nothing(self):
        self.assertFalse(drop_stale("not_loaded_pkg_xyz", self.pkg))

    def test_sim_package_records_load_time(self):
        import sim
        self.assertIsInstance(sim.LOADED_AT, float)


if __name__ == "__main__":
    unittest.main()
