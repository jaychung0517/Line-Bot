"""影子掃描：正式選股程式資料管線轉接（只 import，不修改 pattern_scanner_stage1_integrated.py）。

股票池：fetch_universe（證交所 STOCK_DAY_ALL＋櫃買每日收盤行情，前日量 ≥20 萬股預篩）
歷史日 K：load_history（Yahoo 兩年、快取；不含今日）＋ fetch_realtime／merge_today（證交所 MIS 今日 K 棒）
加權指數：Yahoo ^TWII 兩年；失敗改 FinMind TAIEX（公開 API）。
注意：正式管線的歷史日 K 為原始價（不含除權息還原），與研究（官方還原係數）不同，報告中揭露。
"""
import datetime
import json
import urllib.request

import pandas as pd

FINMIND = "https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockPrice&data_id=TAIEX&start_date={s}&end_date={e}"


def _taiex(ps, today: str) -> pd.DataFrame | None:
    try:
        got = ps.download_history(["^TWII"], period="2y", min_bars=1).get("^TWII")
        if got is not None and len(got):
            t = pd.DataFrame({"date": pd.DatetimeIndex(got.index).strftime("%Y-%m-%d"), "close": got["Close"].to_numpy()})
            if today in set(t["date"]):
                return t
    except Exception as e:  # noqa: BLE001
        print(f"Yahoo ^TWII 失敗：{e}")
    try:
        s = (datetime.date.fromisoformat(today) - datetime.timedelta(days=760)).isoformat()
        body = json.loads(urllib.request.urlopen(FINMIND.format(s=s, e=today), timeout=60).read())
        t = pd.DataFrame(body.get("data", []))
        if len(t):
            return t[t["close"] > 0][["date", "close"]].reset_index(drop=True)
    except Exception as e:  # noqa: BLE001
        print(f"FinMind TAIEX 失敗：{e}")
    return None


class ProductionProvider:
    def load(self) -> dict:
        import pattern_scanner_stage1_integrated as ps
        tw_now = ps.now_tw()
        today = tw_now.strftime("%Y-%m-%d")
        today_mis = tw_now.strftime("%Y%m%d")       # 證交所 MIS 的日期格式（與正式程式相同）
        universe = ps.fetch_universe()
        tickers = [code + suf for code, (name, suf) in universe.items()]
        frames = ps.load_history(tickers, tw_now)
        rt = ps.fetch_realtime(list(universe.items()))
        have_today = 0
        for code, (name, suf) in universe.items():
            t = code + suf
            r = rt.get(code)
            if t in frames and r and r.get("date") == today_mis:
                frames[t] = ps.merge_today(frames[t], r)
                have_today += 1
        coverage = have_today / max(len(universe), 1)
        print(f"股票池 {len(universe)}、歷史 {len(frames)}、今日 K 棒 {have_today}（覆蓋率 {coverage:.0%}）")
        return {"frames": frames, "names": {c: n for c, (n, s) in universe.items()}, "taiex": _taiex(ps, today),
                "coverage": coverage, "market_open": have_today > 0, "today": today}
