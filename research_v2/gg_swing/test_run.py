import json

import numpy as np
import pandas as pd

from research_v2.gg_swing import run as RUN
from research_v2.gg_swing import signals as S
from research_v2.gg_swing import trades as T
from research_v2.gg_swing.test_signals import finish, vcp_df


def vcp_with_followthrough():
    d = vcp_df()
    base = d[["date", "open", "high", "low", "close", "volume"]]
    extra = []
    last = base["close"].iloc[-1]
    for k in range(25):
        c = last * (1 + 0.025 * (k + 1))
        extra.append({"open": c * 0.995, "high": c * 1.01, "low": c * 0.99, "close": c, "volume": 6e6})
    ext = pd.DataFrame(extra)
    ext["date"] = pd.bdate_range(pd.Timestamp(base["date"].iloc[-1]) + pd.Timedelta(days=1),
                                 periods=len(ext)).strftime("%Y-%m-%d")
    return finish(pd.concat([base, ext], ignore_index=True))


def job_for(d, disp=None, attn=None):
    rs = {v: {x: 95.0 for x in d["date"]} for v in S.VERSIONS}
    return ("1234", d, rs, {}, set(), disp or {}, attn or set())


def test_process_code_end_to_end():
    d = vcp_with_followthrough()
    sigs, rows = RUN.process_code(job_for(d))
    day = d["date"].iloc[190]
    assert {s["version"] for s in sigs if s["date"] == day} == {"v1", "v2"}
    tr = pd.DataFrame(rows)
    t = tr[(tr["signal_date"] == day) & tr["exit_id"].notna()]
    assert len(t) == 3 * 6                                   # 只有 O8 成交；組別 v1／v2／v2s
    lim = tr[(tr["signal_date"] == day) & (tr["entry_mode"] == "L")]
    assert set(lim["status"]) == {"NOT_FILLED"}              # 開盤高於限價且盤中沒回到限價
    assert set(t["exit_id"]) == set(T.EXITS)
    x3 = t[(t["exit_id"] == "X3") & (t["variant"] == "v2") & (t["entry_mode"] == "O8")].iloc[0]
    assert x3["exit_reason"] == "TARGET_2R" and x3["net_R"] > 1.5
    fills = json.loads(x3["fills"])
    assert fills[0][0] > day and abs(sum(f[1] for f in fills) - 1) < 1e-9


def test_stop_variant_uses_signal_day_low():
    d = vcp_with_followthrough()[["date", "open", "high", "low", "close", "volume"]].copy()
    d.loc[190, ["open", "low"]] = [53.5, 53.4]                # 訊號日最低價較高
    d.loc[191, ["open", "low"]] = [56.3, 56.0]                # 隔日跳空 4.3%：離結構停損 > 8%
    d = finish(d)
    _, rows = RUN.process_code(job_for(d))
    tr = pd.DataFrame(rows)
    day = d["date"].iloc[190]
    o8 = tr[(tr["signal_date"] == day) & (tr["entry_mode"] == "O8")]
    assert set(o8.loc[o8["variant"] == "v2", "status"]) == {"STOP_TOO_FAR"}
    s1 = o8[o8["variant"] == "v2s"]
    assert len(s1) == 6 and set(s1["stop_note"]) == {"STOP_SIGNAL_LOW"}
    assert abs(s1["stop"].iloc[0] - 53.4) < 1e-9


def test_disposal_excludes_and_attention_tags():
    d = vcp_with_followthrough()
    day, nxt = d["date"].iloc[190], d["date"].iloc[191]
    sigs, rows = RUN.process_code(job_for(d, disp={"1234": [(nxt, nxt)]}, attn={day}))
    s = [x for x in sigs if x["date"] == day]
    assert all(x["disposal"] and x["attention"] for x in s)
    assert not [r for r in rows if r["signal_date"] == day]


def test_portfolio_pipeline():
    d = vcp_with_followthrough()
    sigs, rows = RUN.process_code(job_for(d))
    sig, tr = pd.DataFrame(sigs), pd.DataFrame(rows)
    tp = RUN.portfolio_inputs(tr, sig, pd.DataFrame({"code": ["1234"], "industry": ["半導體業"]}))
    assert set(tp["industry"]) == {"半導體業"}
    close_wide = d.set_index("date")[["a_close"]].rename(columns={"a_close": "1234"})
    nav, ptr, summary = RUN.run_portfolios(tp, close_wide)
    assert len(summary) == 3 * 6 * 2                         # 3 組別 × 6 出場 × F/D（L 未成交）
    assert summary["v2_O8_X3_F"]["n_trades"] >= 1
    assert np.isfinite(summary["v2_O8_X3_F"]["all"]["cagr"])


def test_report_end_to_end(tmp_path):
    from research_v2.gg_swing import report as REP
    from research_v2.mainline.report_r2 import ew_index
    d = vcp_with_followthrough()
    sigs, rows = [], []
    for code in ("1234", "2345", "3456"):
        s, r = RUN.process_code((code,) + job_for(d)[1:])
        sigs += s
        rows += r
    sig, tr = pd.DataFrame(sigs), pd.DataFrame(rows)
    sig.to_parquet(tmp_path / "signals.parquet", index=False)
    tr.to_parquet(tmp_path / "trades.parquet", index=False)
    panel = pd.concat([d.assign(code=c) for c in ("1234", "2345", "3456")])
    ew_index(panel).to_parquet(tmp_path / "ew_index.parquet", index=False)
    close_wide = panel.pivot(index="date", columns="code", values="a_close")
    ind = pd.DataFrame({"code": ["1234", "2345", "3456"], "industry": ["A", "A", "A"]})
    nav, ptr, summary = RUN.run_portfolios(RUN.portfolio_inputs(tr, sig, ind), close_wide)
    nav.to_parquet(tmp_path / "nav.parquet", index=False)
    (tmp_path / "portfolio_summary.json").write_text(json.dumps(summary, default=float))
    (tmp_path / "run_meta.json").write_text(json.dumps({"chip": False, "lists": False, "codes": 3,
                                                        "data_last": d["date"].max()}))
    out = tmp_path / "r.md"
    REP.write(tmp_path, out, None)
    text = out.read_text()
    assert "## 二、36 組逐筆結果" in text and "## 五、事先登錄的判定" in text
    assert "**無（除錯用，不可當結論）**" in text
    assert summary["v2_O8_X3_F"]["skips"].get("同產業已滿", 0) >= 1      # 同產業 3 檔只能買 2 檔
