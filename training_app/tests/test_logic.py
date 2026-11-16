import csv
import io
import json
from pathlib import Path
import sys
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from logic import EXPECTED_SCHEMA, load_gallery, pools, sha256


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

    def test_tampered_image_rejected(self):
        with self.assertRaisesRegex(ValueError,'SHA256'):
            load_gallery(self.make_zip(tamper=True))

if __name__ == '__main__':
    unittest.main()
