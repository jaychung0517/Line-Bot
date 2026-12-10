import numpy as np
import pandas as pd

from research_us.series import build, qa


def _px(dates, close, adj=None):
    return pd.DataFrame({"date": dates, "close": np.asarray(close, float),
                         "adj": np.asarray(adj if adj is not None else close, float)})


def _raw(n=6, l3_from=3, sig_close=None, sig_adj=None, rate=None):
    d = pd.bdate_range("2020-01-01", periods=n).strftime("%Y-%m-%d").tolist()
    c = np.linspace(100, 110, n)
    q = _px(d, sig_close if sig_close is not None else c, sig_adj)
    return {"QQQ": q, "QLD": _px(d, c), "TQQQ": _px(d[l3_from:], c[l3_from:]),
            "DTB3": pd.DataFrame({"date": d, "rate": rate if rate is not None else [1.0] * n})}


def test_build_forward_fills_rate():
    df = build(_raw(rate=[1.0, np.nan, 2.0, np.nan, np.nan, 3.0]), "NDX")
    assert df["rate"].tolist() == [1.0, 1.0, 2.0, 2.0, 2.0, 3.0]


def test_build_rate_missing_date_filled_from_previous():
    r = _raw()
    r["DTB3"] = r["DTB3"].drop(index=[2]).reset_index(drop=True)
    df = build(r, "NDX")
    assert df["rate"].notna().all() and len(df) == 6


def test_build_leveraged_nan_before_listing():
    df = build(_raw(l3_from=3), "NDX")
    assert df["l3_adj"].iloc[:3].isna().all() and df["l3_adj"].iloc[3:].notna().all()


def test_build_switches_signal_to_adj_on_split_jump():
    close = [100, 101, 50, 51, 52, 53]
    adj = [50, 50.5, 50, 51, 52, 53]
    df = build(_raw(sig_close=close, sig_adj=adj), "NDX")
    assert df.attrs["sig_uses_adj"] is True
    assert df["sig_close"].tolist() == adj


def test_qa_flags_big_move():
    close = [100, 100, 130, 130, 130, 130]
    df = build(_raw(sig_close=close), "NDX")
    q = qa(df)
    assert any(m[0] == df["date"].iloc[2] for m in q["big_moves"])
    assert q["dup_dates"] == 0 and q["sig_uses_adj"] is False
