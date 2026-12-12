"""No-network release gates for first-stage success gallery only."""
import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class Stage1ReleaseTests(unittest.TestCase):
    def test_success_only_allowlist_and_expected_pack_count(self):
        code = (ROOT / "apps_script" / "NextRound.gs").read_text(encoding="utf-8")
        match = re.search(r"batchIds:\s*\[([\s\S]*?)\]", code)
        self.assertIsNotNone(match)
        ids = re.findall(r'"(qa20261118-[^"]+)"', match.group(1))
        self.assertEqual(len(ids), 7)
        self.assertEqual(len(set(ids)), 7)
        self.assertEqual(len([p for p in ids if "-success-" in p]), 7)
        self.assertFalse(any("failure" in p or "holdout" in p for p in ids))
        self.assertIn('expectedCount = id === "qa20261118-success-extra-03" ? 20 : 50', code)
        self.assertIn('pack.cases.some(x => x.case_class !== "success" || x.split !== "TRAIN")', code)

    def test_future_phases_not_exposed_by_default(self):
        app = (ROOT / "train_page.py").read_text(encoding="utf-8")
        self.assertIn('secret("TRAINER_RELEASE_PHASE", "stage1")', app)
        self.assertIn('released_modes = MODES[:1] if release_phase == "stage1" else MODES', app)

    def test_no_automatic_sales_or_external_actions(self):
        script = (ROOT / "apps_script" / "NextRound.gs").read_text(encoding="utf-8")
        self.assertNotIn("deleteObject", script)
        self.assertNotIn("makePublic", script)
        self.assertNotIn("qa20261118-failure-01", script)
        self.assertNotIn("qa20261118-holdout-01", script)


if __name__ == "__main__":
    unittest.main()
