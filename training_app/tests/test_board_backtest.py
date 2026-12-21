"""大盤策略頁：2016 起回測與 K 線面板資料（合成資料，不連網）。"""
from pathlib import Path
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from board import backtest  # noqa: E402
import index_strategy as ix  # noqa: E402
from research_index.engine import Costs, simulate  # noqa: E402
from research_index.instruments import daily_returns  # noqa: E402
from research_index.strategies6 import combined_switch  # noqa: E402


def series(n=900, seed=1):
    rng = np.random.default_rng(seed)
    r = rng.normal(0.0004, 0.013, n)
    r[400:430] = -0.012                                   # 製造一段大跌與反彈
    r[430:470] = 0.01
    return pd.bdate_range("2015-01-01", periods=n).strftime("%Y-%m-%d"), 10000 * np.cumprod(1 + r), r


D, C, R = series()
START_IN_SERIES = str(D[300])
SINCE_IN_SERIES = str(D[350])


def raw_inputs():
    i = np.arange(len(D))
    taiex = pd.DataFrame({"date": D, "open": C * 0.998, "max": C * 1.01, "min": C * 0.99, "close": C})
    taiex = pd.concat([taiex, taiex.iloc[[5]], pd.DataFrame([{"date": "2014-12-31", "open": 0, "max": 0, "min": 0,
                                                               "close": 0}])], ignore_index=True)
    tr = pd.DataFrame({"date": D, "price": C * 1.0001 ** i})
    p50 = pd.DataFrame({"date": D, "close": C / 1000})
    div50 = pd.DataFrame(columns=["date", "before_price", "after_price"])
    pl2 = pd.DataFrame({"date": D, "close": 20 * np.cumprod(1 + 2 * R)})
    return {"taiex": taiex, "tr": tr, "p50": p50, "div50": div50, "pl2": pl2}


def hist_frame():
    return pd.DataFrame({"date": D, "open": C * 0.998, "high": C * 1.01, "low": C * 0.99, "close": C})


class SeriesTests(unittest.TestCase):
    def test_build_series_columns_and_cleaning(self):
        s = backtest.build_series(raw_inputs())
        self.assertEqual(list(s.columns), ["date", "taiex_close", "tr", "etf50_adj", "l2_adj", "tx_cont"])
        self.assertEqual(list(s["date"]), list(D))
        self.assertTrue(s["tx_cont"].isna().all())
        self.assertTrue(np.allclose(s["etf50_adj"], C / 1000))


class RunTests(unittest.TestCase):
    def test_weights_follow_combined_switch(self):
        s = backtest.build_series(raw_inputs())
        full = daily_returns(s)
        tgt, flags = combined_switch(full[["date", "taiex_close"]], kind="dd", x=25, bottom_lever=2.0)
        out = backtest.run(s, start=START_IN_SERIES)
        self.assertEqual(out["d"][0], START_IN_SERIES)
        self.assertAlmostEqual(out["s"][0], 100.0, delta=0.5)
        self.assertEqual(out["end"], out["d"][-1])
        self.assertEqual(sorted(out["yr"]), sorted({d[:4] for d in out["d"]}))
        self.assertEqual(set(out["m"]["s"]), {"cagr", "max_dd", "worst_year", "worst_year_label"})
        self.assertEqual(set(out["m"]["b"]), {"cagr", "max_dd", "worst_year", "worst_year_label"})
        mask = (full["date"] >= START_IN_SERIES).to_numpy()
        k0 = int(np.argmax(mask))
        init = {k: float(tgt[k].iloc[k0 - 1]) for k in ("w_50", "w_l2", "w_cash")}
        ref = simulate(full[mask].reset_index(drop=True), tgt[mask].reset_index(drop=True),
                       pd.Series(np.asarray(flags)[mask]), initial=init, costs=Costs())
        self.assertTrue(np.allclose(out["s"], ref["equity"].to_numpy() * 100, atol=0.01))

    def test_buy_hold_matches_0050_return(self):
        s = backtest.build_series(raw_inputs())
        out = backtest.run(s, start=START_IN_SERIES)
        k0 = list(D).index(START_IN_SERIES)
        expect = 100 * C[-1] / C[k0]
        self.assertLess(abs(out["b"][-1] / expect - 1), 0.005)

    def test_yearly_matches_equity(self):
        s = backtest.build_series(raw_inputs())
        out = backtest.run(s, start=START_IN_SERIES)
        last = {}
        for d, v in zip(out["d"], out["s"]):
            last[d[:4]] = v
        years = sorted(last)
        prev = 100.0
        for y in years:
            self.assertAlmostEqual(out["yr"][y][0], round((last[y] / prev - 1) * 100, 1), delta=0.11)
            prev = last[y]

    def test_run_is_plain_json(self):
        import json
        json.dumps(backtest.run(backtest.build_series(raw_inputs()), start=START_IN_SERIES))


class KlineTests(unittest.TestCase):
    def test_kline_payload_lengths_and_since(self):
        hist = hist_frame()
        p = backtest.kline_payload(hist, ix.compute(hist["date"], hist["close"]), since=SINCE_IN_SERIES)
        self.assertEqual(set(p), {"d", "o", "h", "l", "c", "e20", "e60", "e200", "x", "chg"})
        self.assertTrue(all(len(p[k]) == len(p["d"]) for k in ("o", "h", "l", "c", "e20", "e60", "e200", "x")))
        self.assertGreaterEqual(p["d"][0], SINCE_IN_SERIES)
        self.assertTrue(all(c["d"] >= SINCE_IN_SERIES for c in p["chg"]))
        self.assertTrue(all(set(c) == {"d", "frm", "to"} for c in p["chg"]))
        self.assertTrue(all(isinstance(v, int) for v in p["c"]))
        self.assertEqual(p["c"][-1], int(round(C[-1])))

    def test_kline_payload_is_plain_json(self):
        import json
        hist = hist_frame()
        json.dumps(backtest.kline_payload(hist, ix.compute(hist["date"], hist["close"]), since=SINCE_IN_SERIES))


class FetchTests(unittest.TestCase):
    def test_fetch_inputs_datasets(self):
        seen = []

        def getter(url, headers):
            seen.append(url)
            return {"data": [{"date": "2026-12-21", "close": 1.0}]}

        out = backtest.fetch_inputs("2026-12-21", "", getter)
        self.assertEqual(set(out), {"taiex", "tr", "p50", "div50", "pl2"})
        joined = " ".join(seen)
        for part in ("dataset=TaiwanStockTotalReturnIndex", "dataset=TaiwanStockDividendResult", "data_id=00631L",
                     "end_date=2026-12-21"):
            self.assertIn(part, joined)

    def test_fetch_inputs_failure_names_dataset(self):
        def getter(url, headers):
            if "00631L" in url:
                raise OSError("down")
            return {"data": [{"date": "2026-12-21", "close": 1.0}]}

        with self.assertRaises(RuntimeError) as cm:
            backtest.fetch_inputs("2026-12-21", "", getter)
        self.assertIn("回測資料取得失敗：TaiwanStockPrice 00631L", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
