"""Offline tests: private gallery catalog integrity, lazy image hashes, no leakage."""
import hashlib
import json
import sys
from pathlib import Path
from unittest import TestCase, main, mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from private_storage_source import (
    BUCKET_NAME, fetch_private_image, load_private_catalog, _valid_source,
)
from logic import pools


def blob(obj):
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fixture():
    dataset_sha = "a" * 64  # same stable key as archived pilot manifest, supplied in pack
    blind = b"\x89PNG\r\n\x1a\nblind"
    reveal = b"\x89PNG\r\n\x1a\nreveal"
    cases = []
    for i in range(1, 17):
        cid = f"CH_{i:04}"
        success = i <= 8
        cases.append({
            "chart_id": cid, "code": f"{2000 + i}", "T": f"2024-01-{i:02}",
            "split": "VALIDATION" if i in (3,5,12,13) else "TRAIN",
            "case_class": "success" if success else "failure",
            "market_group": "SUCCESS_8MODE_GE2R" if success else "FAILURE_8MODE_LT0R",
            "median_net_R_8mode": "2.25" if success else "-1.20",
            "blind_image": f"packs/pilot16-20261116/blind/{cid}_blind_v1.png",
            "blind_sha256": sha(blind),
            "reveal_image": f"packs/pilot16-20261116/reveal/{cid}_reveal_v1.png",
            "reveal_sha256": sha(reveal),
        })
    pack = {"format": "KLINE_PRIVATE_PACK_V1",
            "batch_id": "pilot16-20261116",
            "source_manifest_sha256": dataset_sha, "cases": cases}
    catalog = {"format": "KLINE_PRIVATE_CATALOG_V1",
               "packs": [{"batch_id": "pilot16-20261116",
                          "manifest_sha256": sha(blob(pack)),
                          "case_count": 16, "image_bytes": 32*len(blind)}]}
    return {
        "catalog.json": blob(catalog),
        "packs/pilot16-20261116/manifest.json": blob(pack),
        cases[0]["blind_image"]: blind,
    }


class PrivateGalleryTests(TestCase):
    def setUp(self):
        self.objects = fixture()
        self.fetch = mock.patch("private_storage_source._bytes",
                                side_effect=lambda u,k,b,p,m: self.objects[p])
        self.fetch.start()

    def tearDown(self):
        self.fetch.stop()

    def test_stable_pilot_progress_and_holdout(self):
        rows = load_private_catalog("https://example.supabase.co", "sb_secret_TEST")
        self.assertEqual(len(rows), 16)
        self.assertEqual(rows[0]["dataset_sha"], "a"*64)
        group = pools(rows)
        self.assertEqual([len(v) for v in group.values()], [6,6,12,4])
        ids = {r["chart_id"] for r in group["第三階段｜進階組"]}
        self.assertFalse(ids & {r["chart_id"] for r in group["實戰驗收｜匿名混合"]})

    def test_corrupt_pack_manifest_rejected(self):
        path = "packs/pilot16-20261116/manifest.json"
        self.objects[path] += b"tampered"
        with self.assertRaisesRegex(ValueError, "SHA256"):
            load_private_catalog("https://example.supabase.co", "sb_secret_TEST")

    def test_image_sha_checked_before_showing(self):
        rows = load_private_catalog("https://example.supabase.co", "sb_secret_TEST")
        r = rows[0]
        image = fetch_private_image("https://example.supabase.co", "sb_secret_TEST",
                                    BUCKET_NAME, r["blind_image"], r["blind_sha256"])
        self.assertTrue(image.startswith(b"\x89PNG"))
        with self.assertRaisesRegex(ValueError, "驗證失敗"):
            fetch_private_image("https://example.supabase.co", "sb_secret_TEST",
                                BUCKET_NAME, r["blind_image"], "b"*64)

    def test_reject_public_keys_and_insecure_url(self):
        for key in ("sb_publishable_unsafe", "anon", ""):
            with self.assertRaises(ValueError):
                _valid_source("https://project.supabase.co", key, BUCKET_NAME)
        with self.assertRaises(ValueError):
            _valid_source("http://project.supabase.co", "sb_secret_TEST", BUCKET_NAME)


if __name__ == "__main__":
    main()
