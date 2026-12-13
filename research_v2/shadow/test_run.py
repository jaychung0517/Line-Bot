import numpy as np
import pandas as pd

from research_v2.shadow.run import run
from research_v2.shadow.testkit import dates, frame, trend

N = 300


class Fake:
    def __init__(self, n=N, coverage=1.0, open_=True):
        d = dates(n)
        up = trend(n, 50, 0.006)
        self.d = d
        self.data = dict(frames={"1101.TW": frame(up, d, spike_at=n - 1), "2002.TW": frame(np.full(n, 30.0), d)},
                         names={"1101": "測試一", "2002": "測試二"},
                         taiex=pd.DataFrame({"date": d.strftime("%Y-%m-%d"), "close": np.linspace(20000, 21000, n)}),
                         coverage=coverage, market_open=open_)

    def load(self):
        return self.data


def read(out, name):
    return pd.read_csv(out / name, dtype={"code": str})


def test_rerun_same_day_no_duplicates(tmp_path):
    f = Fake()
    start = f.d[-3].strftime("%Y-%m-%d")
    run(f, tmp_path, backfill_from=start)
    run(f, tmp_path, backfill_from=start)
    s = read(tmp_path, "signals.csv")
    assert len(s) == 1 and s.iloc[0]["rule"] == "R1C1" and s.iloc[0]["name"] == "測試一"
    assert (tmp_path / "summary.md").exists() and (tmp_path / "positions.csv").exists()
    r = read(tmp_path, "runs.csv")
    assert len(r) == 2 and r.iloc[1]["new_signals"] == 0


def test_second_day_only_new_dates(tmp_path):
    full = Fake(n=N)
    f1 = Fake(n=N)
    f1.data = {**full.data, "frames": {k: v.iloc[:-1] for k, v in full.data["frames"].items()},
               "taiex": full.data["taiex"].iloc[:-1]}
    start = full.d[-3].strftime("%Y-%m-%d")
    run(f1, tmp_path, backfill_from=start)          # 第一天：資料到倒數第二日，沒有爆量
    assert len(read(tmp_path, "signals.csv")) == 0
    run(full, tmp_path, backfill_from=start)        # 第二天：只掃新的一天
    assert len(read(tmp_path, "signals.csv")) == 1
    assert read(tmp_path, "runs.csv")["scanned_dates"].tolist() == [2, 1]


def test_low_coverage_no_signals(tmp_path):
    f = Fake(coverage=0.5)
    run(f, tmp_path, backfill_from=f.d[-3].strftime("%Y-%m-%d"))
    r = read(tmp_path, "runs.csv")
    assert r.iloc[0]["status"] == "LOW_COVERAGE" and len(read(tmp_path, "signals.csv")) == 0


def test_no_today_bar_still_backfills_history(tmp_path):
    f = Fake(open_=False)
    f.data["today"] = (f.d[-1] + pd.Timedelta(days=1)).strftime("%Y-%m-%d")   # 今天的 K 棒沒拿到
    run(f, tmp_path, backfill_from=f.d[-3].strftime("%Y-%m-%d"))
    r = read(tmp_path, "runs.csv")
    assert r.iloc[0]["status"] == "NO_TODAY_BAR" and r.iloc[0]["scanned_dates"] == 3
    assert len(read(tmp_path, "signals.csv")) == 1


def test_low_coverage_skips_only_today(tmp_path):
    f = Fake(coverage=0.5)
    f.data["today"] = f.d[-1].strftime("%Y-%m-%d")                          # 今天的資料不完整
    run(f, tmp_path, backfill_from=f.d[-3].strftime("%Y-%m-%d"))
    r = read(tmp_path, "runs.csv")
    assert r.iloc[0]["status"] == "LOW_COVERAGE" and r.iloc[0]["scanned_dates"] == 2


def test_rescan_when_rule_version_changes(tmp_path):
    f = Fake()
    start = f.d[-3].strftime("%Y-%m-%d")
    old = pd.DataFrame([{"run_utc": "x", "asof": f.d[-1].strftime("%Y-%m-%d"), "coverage": 1.0, "status": "OK",
                         "scanned_dates": 3, "scanned_list": ";".join(x.strftime("%Y-%m-%d") for x in f.d[-3:]),
                         "new_signals": 0, "note": ""}])           # 舊版程式（無 version 欄）已掃過但沒抓到訊號
    old.to_csv(tmp_path / "runs.csv", index=False)
    run(f, tmp_path, backfill_from=start)
    r = read(tmp_path, "runs.csv")
    assert r.iloc[-1]["scanned_dates"] == 3 and len(read(tmp_path, "signals.csv")) == 1
    assert "漏斗" in str(r.iloc[-1]["note"])


class FakeExtra(Fake):
    def load(self, extra_codes=None):
        self.asked = extra_codes
        d = dict(self.data)
        n = len(self.d)
        d["extra_frames"] = {"3021.TWO": frame(np.full(n, 20.0), self.d)} if "3021" in (extra_codes or []) else {}
        return d


def test_tracked_code_outside_pool_gets_data(tmp_path):
    import json
    f = FakeExtra()
    last = f.d[-30].strftime("%Y-%m-%d")
    snaps = tmp_path / "snaps"
    snaps.mkdir()
    (snaps / f"{last}.json").write_text(json.dumps({"date": last, "status": "confirmed", "records": [
        {"stock_code": "3021", "stock_name": "鴻名", "section": "fvg"}]}), encoding="utf-8")
    out = tmp_path / "out"
    run(f, out, backfill_from=f.d[-3].strftime("%Y-%m-%d"), snapshots_dir=snaps)
    e = read(out, "ext_positions.csv")
    assert f.asked == ["3021"] and e.iloc[0]["status"] == "OPEN"
    assert "3021" not in set(read(out, "signals.csv")["code"].astype(str))
