"""影子掃描：部位追蹤（進場、出場、目前報酬、同期基準）。

進出場規則與研究完全相同：重用 research_v2/mainline/exits 的 entry_price 與 _path。
價格用還原價（frames_to_panel 的公司行動係數），避免除權息造成假的停損。
"""
import numpy as np
import pandas as pd

from research_v2.mainline.exits import COST_CONS, COST_MAIN, _path, entry_price, net_pct
from research_v2.mainline.features import pit_adjusted
from research_v2.qa_rules import tick_of

COLS = ["rule", "code", "date", "t_close", "status", "entry_date", "entry_price", "days", "last_date", "ret_main",
        "ret_cons", "exit_date", "exit_price", "exit_reason", "bench_taiex", "bench_ew"]


def _bench(series: pd.Series | None, d0: str, d1: str):
    if series is None or d0 not in series.index or d1 not in series.index:
        return np.nan
    return float((series[d1] / series[d0] - 1) * 100)


def update_positions(signals: pd.DataFrame, panel: pd.DataFrame, taiex: pd.DataFrame | None,
                     ew: pd.DataFrame | None) -> pd.DataFrame:
    tx = taiex.set_index("date")["close"] if taiex is not None else None
    ewc = ew.set_index("date")["close"] if ew is not None else None
    out = []
    adj_cache = {}
    for _, s in signals.iterrows():
        code = s["code"]
        if code not in adj_cache:
            sub = panel[panel["code"] == code].reset_index(drop=True)
            adj_cache[code] = pit_adjusted(sub.assign(**{k: False for k in ("F_NO_TRADE", "F_ZERO_PRICE", "F_OHLC",
                                                                              "F_OFF_TICK", "F_EMERGING", "F_LIMIT")}))
        a = adj_cache[code]
        row = {k: s.get(k) for k in ("rule", "code", "date", "t_close")}
        row.update({k: None for k in COLS if k not in row})
        idx = np.flatnonzero(a["date"].to_numpy() == s["date"])
        if not len(idx):
            row["status"] = "NO_DATA"
            out.append(row); continue
        i = int(idx[0])
        O, H, L, C = (a["a_" + k].to_numpy(float) for k in ("open", "high", "low", "close"))
        dates = a["date"].to_numpy()
        if i + 1 >= len(a):
            row["status"] = "PENDING"
            out.append(row); continue
        mode = "OPEN" if s["rule"] == "R1C1" else "LIMIT_TC"
        st, px = entry_price(O, H, L, C, i, mode)
        if st == "NO_TRADE":
            row["status"] = "PENDING"; out.append(row); continue
        if st == "LIMIT_UP_OPEN":
            row["status"] = "LIMIT_UP"; out.append(row); continue
        if st == "NO_FILL":
            row["status"] = "NO_FILL"; out.append(row); continue
        if s["rule"] == "R1C1" and O[i + 1] > C[i]:
            row["status"] = "NO_ENTRY_GAP"; out.append(row); continue
        if s["rule"] == "R1C1":
            kw = dict(entry=px, max_hold=40, stop=px * 0.9, target=px * 1.2)
        else:
            kw = dict(entry=px, max_hold=60, hold=30, k1_open=bool(np.isclose(px, O[i + 1])))
        j, sells, why = _path(O, H, L, C, i, **kw)
        scale = C[i] / a.at[i, "close"] if a.at[i, "close"] else 1.0
        tick = float(tick_of(np.array([px / scale]))[0]) * scale
        row.update(entry_date=dates[i + 1], entry_price=px / scale)
        if why == "END_OF_DATA":
            row.update(status="OPEN", days=int(j - i), last_date=dates[j],
                       ret_main=net_pct(px, [(1.0, C[j])], COST_MAIN, tick),
                       ret_cons=net_pct(px, [(1.0, C[j])], COST_CONS, tick))
        else:
            row.update(status="CLOSED", days=int(j - i), last_date=dates[j], exit_date=dates[j],
                       exit_price=sells[-1][1] / (C[j] / a.at[j, "close"] if a.at[j, "close"] else 1.0),
                       exit_reason=why, ret_main=net_pct(px, sells, COST_MAIN, tick),
                       ret_cons=net_pct(px, sells, COST_CONS, tick))
        row["bench_taiex"] = _bench(tx, s["date"], row["last_date"])
        row["bench_ew"] = _bench(ewc, s["date"], row["last_date"])
        out.append(row)
    return pd.DataFrame(out, columns=COLS)
