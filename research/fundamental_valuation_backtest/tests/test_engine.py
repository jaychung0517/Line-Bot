"""引擎人工驗算：3 檔股票的小例子（期望值用公式獨立算出，不呼叫引擎的成本函式）。

情境（2020 年，漲跌幅 10%；N = 3；本金 300,000；X1 到價出場）
  第 0 日：評估日。A、B、C 都符合條件 → 次日各下 100,000 的買單
  第 1 日：A 開 100、B 開 40 成交；C 開盤 55 = 漲停（前收 50）且開＝高 → 買不到，順延
  第 2 日：C 開 56（未鎖漲停）成交
  第 3 日：B 最後一筆交易（之後下市）
  第 4 日：A 除息，係數 0.95（股數 ÷ 0.95）；B 已下市 → 以第 3 日收盤 38 出場
  第 5 日：A 收盤 121 >= 目標價 120（還原單位 120×1 / 0.95 換算）→ 第 6 日開盤 120 賣出
"""
import math

import numpy as np
import pandas as pd
import pytest

from research.fundamental_valuation_backtest.src import engine as E
from research.fundamental_valuation_backtest.src import fetch

CFG = fetch.load_config()
RATE = 0.001425 * 0.6
SLIP = 0.001
TAX = 0.003


def comm(v):
    return max(20.0, v * RATE)


def make():
    cal = pd.bdate_range("2020-03-02", periods=9)
    rows = []

    def add(sid, i, o, h, l, c, v=1e6):
        rows.append(dict(date=cal[i], stock_id=sid, open=o, high=h, low=l, close=c, volume=v, money=v * c))
    for i in range(9):
        a = {0: 100, 1: 101, 2: 102, 3: 103, 4: 98, 5: 121, 6: 119, 7: 119, 8: 119}[i]
        add("A", i, 100 if i == 1 else (120 if i == 6 else a), max(a, 121 if i == 5 else a, 120 if i == 6 else a),
            min(a, 100 if i == 1 else a), a)
    for i in range(4):
        add("B", i, 40, 41, 37, [40, 39, 38.5, 38][i])
    for i in range(9):
        o, h = {1: (55, 55), 2: (56, 57)}.get(i, (50 + i, 50 + i))
        add("C", i, o, h, min(o, 50), 50 if i == 0 else o)
    price = pd.DataFrame(rows)
    fac = pd.DataFrame([dict(stock_id="A", date=cal[4], factor=0.95)])
    md = E.build_market(price, fac, cal)
    feats = pd.DataFrame([dict(date=cal[0], stock_id=s, eps=5.0, ttm_nm=0.1, fwd_pe=10, pe_p50=12, pe_p80=24,
                               rev3m_yoy=0.2, gm_chg=0.0, upside=u, target_price=tp, neg_yoy_streak=0, close=c)
                          for s, u, tp, c in (("A", 0.2, 120.0, 100), ("B", 0.1, 60.0, 40), ("C", 0.3, 65.0, 50))])
    elig = np.ones_like(md.close, dtype=bool)
    return cal, md, feats, elig


def test_three_stock_hand_check():
    cal, md, feats, elig = make()
    r = E.run_backtest(md, feats, elig, [cal[0]], CFG, str(cal[0].date()), str(cal[-1].date()),
                       exit_method="X1", n_max=3, cash_mode="C0", capital=300_000)
    tr = r["trades"].set_index("stock_id")
    nav = r["nav"]["nav"]

    # 買進：預算 100,000，成交價 = 開盤 × 1.001，股數 = 預算 / (成交價 × (1 + 費率))
    qa = 100_000 / (100 * 1.001 * (1 + RATE))
    assert r["nav"]["cash"].iloc[1] == pytest.approx(100_000, abs=0.01)   # C 第 1 日沒買到
    assert r["nav"]["cash"].iloc[2] == pytest.approx(0, abs=0.01)         # 第 2 日 C 成交

    # B 下市：第 4 日以第 3 日收盤 38 出場
    qb = 100_000 / (40 * 1.001 * (1 + RATE))
    gross_b = qb * 38 * (1 - SLIP)
    net_b = gross_b - comm(gross_b) - gross_b * TAX
    assert tr.loc["B", "reason"] == "下市／停止交易"
    assert tr.loc["B", "exit_date"] == cal[4]
    assert tr.loc["B", "proceeds"] == pytest.approx(net_b, rel=1e-9)

    # A：除息後股數 ÷ 0.95；第 5 日收盤 121 觸發，第 6 日開盤 120 賣出
    qa2 = qa / 0.95
    gross_a = qa2 * 120 * (1 - SLIP)
    net_a = gross_a - comm(gross_a) - gross_a * TAX
    assert tr.loc["A", "reason"] == "X1 到目標價"
    assert tr.loc["A", "exit_date"] == cal[6]
    assert tr.loc["A", "proceeds"] == pytest.approx(net_a, rel=1e-9)
    assert tr.loc["A", "ret"] == pytest.approx(net_a / 100_000 - 1, rel=1e-9)

    # 第 4 日（除息日）淨值：A 股數 qa/0.95 × 98 + C 市值 + 現金（B 出場所得）
    qc = 100_000 / (56 * 1.001 * (1 + RATE))
    assert nav.iloc[4] == pytest.approx(qa2 * 98 + qc * 54 + net_b, rel=1e-9)
    # 最後一天：A 已賣、C 持有
    assert nav.iloc[-1] == pytest.approx(net_a + net_b + qc * 58, rel=1e-9)


def test_limit_price_ticks():
    assert E.limit_prices(50, 0.10) == (55.0, 45.0)
    up, dn = E.limit_prices(123.5, 0.10)       # 135.85 → 135.5；111.15 → 111.5
    assert (up, dn) == (135.5, 111.5)
    assert E.limit_prices(100, 0.07)[0] == pytest.approx(107.0)


def test_min_commission_and_integer_shares():
    c = E.Costs(CFG["costs"])
    q, ex, spend = c.buy(500, 20_000, integer=True)    # 零股：20,000 / 500.5 → 39 股
    assert q == 39 and spend == pytest.approx(39 * 500.5 + 20)    # 手續費 16.7 → 最低 20
    ex, net = c.sell(500, 39)
    g = 39 * 499.5
    assert net == pytest.approx(g - 20 - g * 0.003)


def test_limit_down_sell_deferred():
    cal = pd.bdate_range("2021-01-04", periods=5)
    rows = []
    closes = [100, 94, 84.6, 85, 85]
    for i, c in enumerate(closes):
        o = {1: 100, 2: 84.6, 3: 86}.get(i, c)
        rows.append(dict(date=cal[i], stock_id="D", open=o, high=max(o, c), low=min(o, c), close=c, volume=1e6, money=1e8))
    md = E.build_market(pd.DataFrame(rows), None, cal)
    feats = pd.DataFrame([dict(date=cal[0], stock_id="D", eps=5.0, ttm_nm=0.1, fwd_pe=10, pe_p50=12, pe_p80=24,
                               rev3m_yoy=0.2, gm_chg=0.0, upside=0.2, target_price=150.0, neg_yoy_streak=0, close=100)])
    elig = np.ones_like(md.close, dtype=bool)
    cfg = {**CFG, "exit": {**CFG["exit"], "x4a_stop": 0.95}}
    r = E.run_backtest(md, feats, elig, [cal[0]], cfg, str(cal[0].date()), str(cal[-1].date()),
                       exit_method="X4a", n_max=1, capital=100_000, base_x3="X3a")
    t = r["trades"].iloc[0]
    # 第 1 日開盤 100 買進（成交 100.1）；收盤 94 <= 100.1×0.95 → 觸發
    # 第 2 日開盤 84.6 = 跌停（前收 94）且開＝低 → 賣不掉；第 3 日開盤 86 成交
    assert t["exit_date"] == cal[3] and t["reason"] == "X4a 災難停損"
    g = (100_000 / (100 * 1.001 * (1 + RATE))) * 86 * (1 - SLIP)
    assert t["proceeds"] == pytest.approx(g - comm(g) - g * TAX, rel=1e-9)


def test_buy_with_budget_below_min_commission_terminates():
    c = E.Costs(CFG["costs"])
    assert c.buy(100, 15, integer=False)[0] == 0
    q, ex, spend = c.buy(100, 5_000, integer=False)       # 手續費 4.3 → 最低 20
    assert spend == pytest.approx(5_000) and q == pytest.approx((5_000 - 20) / 100.1)


def test_x3_valuation_exit_toggle():
    from research.fundamental_valuation_backtest.src.exits import ExitRule, Position
    row = {"neg_yoy_streak": 0, "rev3m_yoy": 0.1, "gm_chg": 0.0, "eps": 5.0, "fwd_pe": 30.0, "pe_p80": 20.0}
    p = Position("A", 0, 1.0, 0, 100.0, 100.0)
    xc = dict(CFG["exit"])
    assert ExitRule("X2", xc, 10).on_eval(p, row, 1) == "X2④ 估值過高"          # X2 一定保留 ④
    assert ExitRule("X3a", {**xc, "x3_keep_valuation_exit": False}, 10).on_eval(p, row, 1) is None
    assert ExitRule("X3a", {**xc, "x3_keep_valuation_exit": True}, 10).on_eval(p, row, 1) == "X2④ 估值過高"
