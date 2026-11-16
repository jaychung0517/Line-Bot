import csv
import io
import json
from pathlib import Path
import sys
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from logic import EXPECTED_SCHEMA, case_financials, load_gallery, pools, sha256


class GalleryTests(unittest.TestCase):
    def make_zip(self, tamper=False):
        success = {2,3,6,8,9,11,13,16}  # synthetic fixture; NOT the real labels
        rows = []
        files = {}
        for n in range(1,17):
            cid=f"CH_{n:04d}"
            row={"chart_id":cid, "market_group":"SUCCESS_8MODE_GE2R" if n in success else "FAILURE_8MODE_LT0R"}
            for kind in ("blind","reveal"):
                path=f"{kind}/{cid}_{kind}_v1.png"
                png=b"image_"+path.encode()
                files[path]=png
                row[f"{kind}_image"]=path
                row[f"{kind}_sha256"]=sha256(png)
            rows.append(row)
        head=rows[0].keys()
        text=io.StringIO()
        writer=csv.DictWriter(text,fieldnames=head)
        writer.writeheader();writer.writerows(rows)
        manifest={"schema":EXPECTED_SCHEMA,"files":{p:sha256(b) for p,b in files.items()}}
        manifest["files"]["qa/chart_index_PRIVATE_spoiler.csv"] = sha256(text.getvalue().encode())
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as z:
            z.writestr("qa/chart_index_PRIVATE_spoiler.csv",text.getvalue())
            z.writestr("qa/final_manifest_SHA256.json",json.dumps(manifest))
            for p,b in files.items():
                z.writestr(p,b + (b'bad' if tamper and p.startswith('blind/') else b''))
        return out.getvalue()

    def test_16_cases_32_images_and_disjoint_holdout(self):
        rows, images, _ = load_gallery(self.make_zip())
        buckets=pools(rows)
        train_ids={r['chart_id'] for mode,rs in buckets.items() if '階段' in mode for r in rs}
        holdout_ids={r['chart_id'] for r in buckets['實戰驗收｜匿名混合']}
        self.assertEqual((len(rows),len(images)),(16,32))
        self.assertEqual((len(train_ids),len(holdout_ids)),(12,4))
        self.assertFalse(train_ids & holdout_ids)

    def test_four_modes_and_separate_training(self):
        rows, _, _ = load_gallery(self.make_zip())
        groups = pools(rows)
        self.assertEqual(list(groups), [
            "第一階段｜成功組", "第二階段｜失敗組",
            "第三階段｜進階組", "實戰驗收｜匿名混合"
        ])
        self.assertEqual([len(groups[name]) for name in groups], [6, 6, 12, 4])
        self.assertTrue(all(r["market_group"].startswith("SUCCESS") for r in groups["第一階段｜成功組"]))
        self.assertTrue(all(r["market_group"].startswith("FAILURE") for r in groups["第二階段｜失敗組"]))
        self.assertFalse({r["chart_id"] for r in groups["第三階段｜進階組"]} &
                         {r["chart_id"] for r in groups["實戰驗收｜匿名混合"]})

    def test_optional_percent_and_cash_without_r_invention(self):
        row = {"median_net_R_8mode": "2.5"}
        empty = case_financials(row, 60000)
        self.assertEqual(empty["r"], 2.5)
        self.assertIsNone(empty["pct"])
        self.assertIsNone(empty["cash"])
        row["net_return_pct"] = "4.25"
        inferred = case_financials(row, 60000)
        self.assertEqual(inferred["cash"], 2550)
        self.assertIn("估算", inferred["cash_kind"])
        row.update({"fixed_investment_net_pnl_twd": "2420", "fixed_investment_twd": "60000"})
        official = case_financials(row, 60000)
        self.assertEqual(official["cash"], 2420)
        self.assertIn("研究來源", official["cash_kind"])

    def test_corrupted_spoiler_index_rejected(self):
        original = self.make_zip()
        src = zipfile.ZipFile(io.BytesIO(original))
        changed = io.BytesIO()
        with zipfile.ZipFile(changed, "w") as dst:
            for name in src.namelist():
                data = src.read(name)
                if name.endswith("chart_index_PRIVATE_spoiler.csv"):
                    data = data.replace(b"SUCCESS_8MODE_GE2R", b"FAILURE_8MODE_LT0R", 1)
                dst.writestr(name, data)
        with self.assertRaisesRegex(ValueError, "索引 SHA256"):
            load_gallery(changed.getvalue())

    def test_tampered_image_rejected(self):
        with self.assertRaisesRegex(ValueError,'SHA256'):
            load_gallery(self.make_zip(tamper=True))

if __name__ == '__main__':
    unittest.main()
