"""Offline regression tests: stage-one blind favorites and private analysis."""
import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from favorites import (
    FAVORITE_TAGS, add_favorite, remove_favorite, list_favorites,
    save_favorite_features, visible_favorites, favorite_tag_options,
    normalize_reason_tag, favorite_tag_counts,
    favorite_tag_pair_counts, export_private_favorites_csv,
)
from rounds import STAGE1, case_key, start_round, mark_viewed, latest_round
from storage import RecordStore


def sample(chart_id="CH_69096413", sha=None, cls="success", split="TRAIN"):
    return {
        "dataset_sha": sha or "a" * 64,
        "chart_id": chart_id,
        "case_class": cls,
        "split": split,
        "code": "2330",
        "T": "2022-04-21",
        "median_net_R_8mode": "4.0",
    }


class FavoriteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store_path = Path(self.tmp.name) / "rounds.sqlite3"

    def tearDown(self):
        self.tmp.cleanup()

    def db(self):
        return RecordStore(self.store_path)

    def test_blind_add_reload_across_devices_and_remove(self):
        row = sample()
        with self.db() as conn:
            self.assertTrue(add_favorite(conn, "local", row))
            self.assertFalse(add_favorite(conn, "local", row))
        with self.db() as conn:  # simulated new device / new process
            favorites = list_favorites(conn, "local")
            self.assertIn(case_key(row), favorites)
            self.assertEqual(favorites[case_key(row)]["tags"], ())
            self.assertTrue(remove_favorite(conn, "local", row))
            self.assertFalse(remove_favorite(conn, "local", row))
        with self.db() as conn:
            self.assertEqual(list_favorites(conn, "local"), {})

    def test_success_only_and_no_validation_leak(self):
        with self.db() as conn:
            for other in (sample(cls="failure"), sample(split="VALIDATION"),
                          sample(cls="boundary"), sample(cls="normal")):
                with self.assertRaisesRegex(ValueError, "僅支援"):
                    add_favorite(conn, "local", other)
            self.assertEqual(list_favorites(conn, "local"), {})
        row = sample()
        with self.db() as conn:
            add_favorite(conn, "local", row)
            favorites = list_favorites(conn, "local")
        self.assertEqual(visible_favorites(
            [row, sample(chart_id="CH_3210", cls="failure"),
             sample(chart_id="CH_4321", split="VALIDATION")], favorites), [row])

    def test_reviewer_isolation(self):
        row = sample()
        with self.db() as conn:
            add_favorite(conn, "a", row)
            self.assertEqual(list_favorites(conn, "b"), {})
            add_favorite(conn, "b", row)
            remove_favorite(conn, "a", row)
        with self.db() as conn:
            self.assertEqual(list_favorites(conn, "a"), {})
            self.assertEqual(len(list_favorites(conn, "b")), 1)

    def test_tags_notes_only_after_favorite_and_no_spoiler_export(self):
        row = sample()
        with self.db() as conn:
            self.assertFalse(save_favorite_features(
                conn, "local", row, [FAVORITE_TAGS[0]], "很容易辨識"))
            add_favorite(conn, "local", row)
            self.assertTrue(save_favorite_features(
                conn, "local", row, [FAVORITE_TAGS[0], FAVORITE_TAGS[4]],
                "低點連續墊高"))
        with self.db() as conn:
            favorites = list_favorites(conn, "local")
        self.assertEqual(
            favorites[case_key(row)]["tags"],
            (FAVORITE_TAGS[0], FAVORITE_TAGS[4], "低點連續墊高"))
        self.assertEqual(
            favorite_tag_counts(favorites, [row]),
            [(FAVORITE_TAGS[0], 1), (FAVORITE_TAGS[4], 1),
             ("低點連續墊高", 1)])
        self.assertCountEqual(
            favorite_tag_pair_counts(favorites, [row]),
            [((FAVORITE_TAGS[0], FAVORITE_TAGS[4]), 1),
             ((FAVORITE_TAGS[0], "低點連續墊高"), 1),
             ((FAVORITE_TAGS[4], "低點連續墊高"), 1)])
        blob = export_private_favorites_csv(favorites, [row])
        result = list(csv.DictReader(io.StringIO(blob.decode("utf-8-sig"))))
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["chart_id"], row["chart_id"])
        self.assertNotIn("2330", blob.decode("utf-8-sig"))
        self.assertNotIn("2022-04-21", blob.decode("utf-8-sig"))
        self.assertNotIn("4.0", blob.decode("utf-8-sig"))
        self.assertNotIn("TRAINER_STORAGE_SECRET_KEY", blob.decode("utf-8-sig"))

    def test_note_promoted_then_reused_on_another_success_case(self):
        first = sample(chart_id="CH_0011")
        second = sample(chart_id="CH_0012")
        reason = "量縮三週後 突破前高"
        with self.db() as conn:
            add_favorite(conn, "local", first)
            add_favorite(conn, "local", second)
            self.assertTrue(save_favorite_features(
                conn, "local", first, [FAVORITE_TAGS[1]],
                " 量縮三週後  突破前高 "))
        # New connection simulates switching iPad -> desktop.
        with self.db() as conn:
            favs = list_favorites(conn, "local")
            available = favorite_tag_options(favs, [first, second])
            self.assertEqual(available.count(reason), 1)
            self.assertIn(reason, favs[case_key(first)]["tags"])
            self.assertTrue(save_favorite_features(
                conn, "local", second, [reason], ""))
        with self.db() as conn:
            favs = list_favorites(conn, "local")
        self.assertIn(reason, favs[case_key(second)]["tags"])
        self.assertEqual(
            dict(favorite_tag_counts(favs, [first, second]))[reason], 2)
        pairs = dict(favorite_tag_pair_counts(favs, [first, second]))
        self.assertEqual(pairs[(FAVORITE_TAGS[1], reason)], 1)
        self.assertEqual(favs[case_key(second)]["note"], "")

    def test_custom_tag_scope_and_reject_unrecognized_labels(self):
        first = sample(chart_id="CH_0031")
        second = sample(chart_id="CH_0032")
        with self.db() as conn:
            add_favorite(conn, "reviewer-a", first)
            add_favorite(conn, "reviewer-b", second)
            save_favorite_features(
                conn, "reviewer-a", first, [], "週線收斂後重新轉強")
            with self.assertRaises(ValueError):
                save_favorite_features(
                    conn, "reviewer-b", second, ["週線收斂後重新轉強"], "")
            fav_b = list_favorites(conn, "reviewer-b")
        self.assertNotIn("週線收斂後重新轉強",
                         favorite_tag_options(fav_b, [second]))

    def test_tag_dedup_and_blind_only_options(self):
        row = sample()
        forbidden = sample(chart_id="CH_0098", split="VALIDATION")
        with self.db() as conn:
            add_favorite(conn, "local", row)
            save_favorite_features(conn, "local", row, [], "  量縮  整理 ")
            saved = list_favorites(conn, "local")
            options = favorite_tag_options(saved, [row, forbidden])
            self.assertIn("量縮 整理", options)
            self.assertEqual(options.count("量縮 整理"), 1)
            save_favorite_features(conn, "local", row, ["量縮 整理"], "量縮   整理")
            saved = list_favorites(conn, "local")
        self.assertEqual(saved[case_key(row)]["tags"], ("量縮 整理",))
        self.assertNotIn(case_key(forbidden), saved)

    def test_preexisting_notes_become_selectable_without_data_migration(self):
        first = sample(chart_id="CH_0051")
        other = sample(chart_id="CH_0052")
        with self.db() as conn:
            add_favorite(conn, "local", first)
            add_favorite(conn, "local", other)
            # Simulate older records saved before automatic tagging existed.
            conn.execute(
                "UPDATE training_favorites SET note=? WHERE reviewer=? AND chart_id=?",
                ("低點不再破前低", "local", first["chart_id"]))
            saved = list_favorites(conn, "local")
        self.assertIn(
            "低點不再破前低", favorite_tag_options(saved, [first, other]))

    def test_long_note_preserved_and_csv_formulas_protected(self):
        row = sample()
        reason = "=SOMEFORMULA(" + "a" * 160 + ")"
        self.assertLessEqual(len(reason), 180)
        self.assertEqual(normalize_reason_tag("  量縮\t  放大 "), "量縮 放大")
        with self.db() as conn:
            add_favorite(conn, "local", row)
            save_favorite_features(conn, "local", row, [], reason)
            saved = list_favorites(conn, "local")
        self.assertIn(reason, saved[case_key(row)]["tags"])
        content = export_private_favorites_csv(saved, [row]).decode("utf-8-sig")
        self.assertIn("'=SOMEFORMULA(", content)
        self.assertNotIn("2330", content)

    def test_escaped_csv_formula_note(self):
        row = sample()
        with self.db() as conn:
            add_favorite(conn, "local", row)
            save_favorite_features(conn, "local", row, [], "=HYPERLINK(\"evil\")")
        with self.db() as conn:
            values = list_favorites(conn, "local")
        result = export_private_favorites_csv(values, [row]).decode("utf-8-sig")
        self.assertIn("'=HYPERLINK", result)
        self.assertNotIn("2330", result)

    def test_reject_invalid_tags_note_and_reviewer(self):
        row = sample()
        with self.db() as conn:
            add_favorite(conn, "local", row)
            for bad in (["數據看未來"], [FAVORITE_TAGS[1], FAVORITE_TAGS[1]]):
                with self.assertRaises(ValueError):
                    save_favorite_features(conn, "local", row, bad, "test")
            with self.assertRaises(ValueError):
                save_favorite_features(conn, "local", row, [], "N" * 181)
            with self.assertRaises(ValueError):
                add_favorite(conn, "", row)

    def test_favorite_does_not_change_round_progress(self):
        rows = [sample(chart_id=f"CH_{i:04}") for i in range(1, 7)]
        with self.db() as conn:
            round_info = start_round(conn, "local", STAGE1, rows)
            before = latest_round(conn, "local")
            add_favorite(conn, "local", rows[0])
            save_favorite_features(conn, "local", rows[0], [FAVORITE_TAGS[0]], "")
            after = latest_round(conn, "local")
            self.assertEqual(before, after)
            mark_viewed(conn, "local", round_info["round_no"], *case_key(rows[0]))
        with self.db() as conn:
            state = latest_round(conn, "local")
            self.assertEqual(sum(bool(x["viewed_utc"]) for x in state["items"]), 1)
            self.assertEqual(len(list_favorites(conn, "local")), 1)

    def test_migration_sql_does_not_change_old_tables(self):
        sql = (Path(__file__).resolve().parents[1] / "sql"
               / "favorites_schema_migration.sql").read_text()
        self.assertIn("CREATE TABLE IF NOT EXISTS public.training_favorites", sql)
        self.assertIn("ENABLE ROW LEVEL SECURITY", sql)
        self.assertIn("REVOKE ALL", sql)
        for banned in ("DROP TABLE", "DELETE FROM", "TRUNCATE", "ALTER TABLE public.training_rounds"):
            self.assertNotIn(banned, sql)


if __name__ == "__main__":
    unittest.main()
