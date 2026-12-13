"""Offline tests: V2 live-render gallery pack parsing, rendering and cache."""
import hashlib
import io
import json
import sys
import unittest
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import kline_render  # noqa: E402
from live_gallery import LiveRenderer, merge_packs, parse_pack  # noqa: E402
import private_storage_source  # noqa: E402
from unittest import mock  # noqa: E402
from logic import case_financials, pools  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n"
SERIES_SHA = hashlib.sha256(b"KLINE_LIVE_SERIES|test").hexdigest()


def make_pack(n=3, tamper=False, drop_window=False, start=0, series=SERIES_SHA):
    rng = np.random.default_rng(1)
    cases, frames = [], []
    for k in range(n):
        cid = f"CH_{10000000 + start + k}"
        x = np.arange(-80, 41)
        c = 100 + np.cumsum(rng.normal(0, 1, len(x)))
        c = c - c[80] + 100
        o = c + rng.normal(0, .3, len(x))
        df = pd.DataFrame({"chart_id": cid, "x": x.astype("int16"), "open": o, "high": np.maximum(o, c) + .5,
                           "low": np.minimum(o, c) - .5, "close": c,
                           **{f"ema{m}": c for m in (5, 10, 20, 23, 60)},
                           "vol_m": np.abs(rng.normal(2, 1, len(x))), "vma5": 2.0, "vma20": 2.0})
        if not (drop_window and k == 0):
            frames.append(df)
        cases.append({"chart_id": cid, "code": "2330", "T": f"2024-01-{(start + k) % 28 + 1:02d}", "case_class": "success",
                      "split": "TRAIN", "entry_n": 100.5, "stop_n": 96.0, "R0_pct": 4.5, "R0_atr": 1.5,
                      "days_to_2R": 6, "reachable_max_R": 2.4, "raw_max_R40": 3.0, "ret_T5": 2.0,
                      "ret_T10": 3.0, "ret_T20": 5.0, "ret_T40": 6.0, "median_net_R_8mode": None,
                      "modes": [{"mode": "E0_EMA5", "status": "SIMULATED_EXIT", "R": 0.4, "exit": "2024-01-20"},
                                {"mode": "E1_EMA5", "status": "INELIGIBLE_TARGET", "R": None, "exit": None}]})
    cj = json.dumps({"format": "KLINE_LIVE_PACK_V1", "cases": cases}).encode()
    buf = io.BytesIO()
    pd.concat(frames).to_parquet(buf, index=False)
    wb = buf.getvalue()
    manifest = {"format": "KLINE_LIVE_PACK_V1", "series_sha256": series, "case_count": n,
                "cases_sha256": hashlib.sha256(cj).hexdigest(), "windows_sha256": hashlib.sha256(wb).hexdigest()}
    if tamper:
        cj = cj.replace(b"2330", b"2317")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest))
        z.writestr("cases.json", cj)
        z.writestr("windows.parquet", wb)
    return out.getvalue()


class LiveGalleryTests(unittest.TestCase):
    def test_parse_uses_stable_series_key_and_pools_as_stage1(self):
        rows, windows = parse_pack(make_pack())
        self.assertEqual(len(rows), 3)
        self.assertTrue(all(r["dataset_sha"] == SERIES_SHA for r in rows))
        self.assertEqual(len(pools(rows)["第一階段｜成功組"]), 3)
        self.assertEqual(set(windows), {r["chart_id"] for r in rows})

    def test_tampered_or_incomplete_pack_rejected(self):
        with self.assertRaises(ValueError):
            parse_pack(make_pack(tamper=True))
        with self.assertRaises(ValueError):
            parse_pack(make_pack(drop_window=True))

    def test_blind_render_has_no_future_bars_and_reveal_renders(self):
        rows, windows = parse_pack(make_pack(1))
        w = windows[rows[0]["chart_id"]]
        self.assertEqual(int(kline_render._cut(w, 0)["x"].max()), 0)
        for fn in (kline_render.render_blind, kline_render.render_reveal):
            png = fn(w, rows[0])
            self.assertTrue(png.startswith(PNG))
            self.assertGreater(len(png), 20_000)

    def test_renderer_cache_and_prefetch(self):
        rows, windows = parse_pack(make_pack(2))
        r = LiveRenderer(windows)
        r.prefetch(rows[1], "blind")
        data, _ = r.get(rows[1], "blind")
        self.assertTrue(data.startswith(PNG))
        again, hit = r.get(rows[1], "blind")
        self.assertTrue(hit)
        self.assertEqual(again, data)

    def test_missing_median_r_is_not_fabricated(self):
        rows, _ = parse_pack(make_pack(1))
        self.assertIsNone(case_financials(rows[0], 60000)["r"])


if __name__ == "__main__":
    unittest.main()


class MultiPackTests(unittest.TestCase):
    def test_year_packs_merge_and_overlap_deduplicated(self):
        rows, windows = merge_packs([make_pack(3, start=0), make_pack(3, start=2)])
        self.assertEqual(len(rows), 5)  # CH_..02 appears in both packs, kept once
        self.assertEqual(len(windows), 5)
        self.assertEqual(windows["CH_10000002"]["close"].dtype.name, "float32")

    def test_different_series_rejected(self):
        other = hashlib.sha256(b"other").hexdigest()
        with self.assertRaises(ValueError):
            merge_packs([make_pack(2), make_pack(2, start=5, series=other)])

    def test_list_objects_returns_zip_files_only_in_folder(self):
        resp = mock.Mock(status_code=200)
        resp.json.return_value = [
            {"name": "success-reach-2R-v1_2016.zip", "id": "a"},
            {"name": "live_pack_v1.zip", "id": "b"},
            {"name": "subfolder", "id": None},
            {"name": "../evil.zip", "id": "c"},
        ]
        with mock.patch("private_storage_source.requests.post", return_value=resp) as post:
            names = private_storage_source.list_objects(
                "https://abc.supabase.co", "sb_secret_x", "kline-gallery-private", "live")
        self.assertEqual(names, ["live/success-reach-2R-v1_2016.zip", "live/live_pack_v1.zip"])
        self.assertEqual(post.call_args.kwargs["json"]["prefix"], "live")
        self.assertNotIn("Authorization", post.call_args.kwargs["headers"])  # sb_secret: apikey only


class BundledFontTests(unittest.TestCase):
    """Streamlit Cloud has no system CJK font: every chart glyph must be bundled."""

    def test_every_chart_character_is_in_bundled_fonts(self):
        from fontTools.ttLib import TTFont
        src = (Path(kline_render.__file__)).read_text(encoding="utf-8")
        needed = {c for c in src if ord(c) > 127} | {chr(i) for i in range(32, 127)}
        fonts = sorted(kline_render.FONT_DIR.glob("NotoSansCJKtc-Subset-*.otf"))
        self.assertEqual(len(fonts), 2)
        for f in fonts:
            cmap = TTFont(f).getBestCmap()
            missing = sorted(c for c in needed if ord(c) not in cmap and c not in "\n\t")
            self.assertEqual(missing, [], f"{f.name} 缺字，請重跑 fonts/make_subset.py")

    def test_bundled_font_is_selected(self):
        self.assertEqual(kline_render._font(), kline_render.BUNDLED_FAMILY)
