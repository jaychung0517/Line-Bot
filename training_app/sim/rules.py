"""模擬下單的交易規則（純函式，不連網、不碰 Streamlit）。

規格：docs/superpowers/specs/2026-12-12-sim-trading-design.md 第 3 節。
- 買入：按下買入之後的下一個交易日開盤價（回頭補買也一樣）。
- 賣出：按下那天的收盤價（晚上按也一樣）；非交易日按 → 最近一個交易日收盤。
- 停損單：docs/superpowers/specs/2026-12-15-sim-stoploss-design.md（碰到停損 → min(開盤, 停損) 出場）。
- 日期一律 YYYY-MM-DD 字串；時間判斷一律換成台灣時間。
"""
from __future__ import annotations

import bisect
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TPE = ZoneInfo("Asia/Taipei")
OPEN_TIME = time(9, 0)


@dataclass
class Trade:
    """試算表的一列＝一筆交易。buy_price 為 None＝待開盤；有 sell_date 沒 sell_price＝待收盤。"""
    click: str
    code: str
    name: str = ""
    tag: str = ""
    note: str = ""
    buy_price: float | None = None
    sell_date: str | None = None
    sell_price: float | None = None
    ret: float | None = None
    row: int | None = None
    locked: bool = False   # 價格／日期欄被手動改成認不出來的內容：只顯示，不寫入
    industry: str = ""     # J 欄：官方產業別（FinMind TaiwanStockInfo）
    chain: str = ""        # K 欄：櫃買產業價值鏈細分類（參考用）
    stop: float | None = None       # L 欄：停損價（條件單，碰到就出場）
    stop_from: str | None = None    # M 欄：停損生效日（含）；空白＝還沒生效

    @property
    def key(self) -> tuple[str, str]:
        return (self.click, self.code)


def _d(day: str) -> date:
    return date.fromisoformat(day)


def taipei_now(now: datetime) -> datetime:
    return now.astimezone(TPE)


def is_trading_day(day: str, holidays: set[str]) -> bool:
    return _d(day).weekday() < 5 and day not in holidays


def next_trading_day(day: str, holidays: set[str]) -> str:
    d = _d(day)
    while True:
        d += timedelta(days=1)
        if is_trading_day(d.isoformat(), holidays):
            return d.isoformat()


def sell_target_date(now: datetime, holidays: set[str]) -> str:
    d = taipei_now(now).date()
    while not is_trading_day(d.isoformat(), holidays):
        d -= timedelta(days=1)
    return d.isoformat()


def fill_buy(click: str, bars: dict) -> tuple[str, float] | None:
    i = bisect.bisect_right(bars["d"], click)
    return (bars["d"][i], float(bars["o"][i])) if i < len(bars["d"]) else None


def fill_sell(sell_date: str, bars: dict) -> float | None:
    ds = bars["d"]
    i = bisect.bisect_left(ds, sell_date)
    if i < len(ds) and ds[i] == sell_date:
        return float(bars["c"][i])
    if i < len(ds) and i > 0:          # 那天沒有 K 棒、但已有更晚的（臨時休市）→ 前一根收盤
        return float(bars["c"][i - 1])
    return None


def status(t: Trade, now: datetime, holidays: set[str]) -> str:
    if t.sell_price is not None:
        return "closed"
    if t.sell_date:
        return "pending_close"
    if t.buy_price is not None:
        return "open"
    opens = datetime.combine(_d(next_trading_day(t.click, holidays)), OPEN_TIME, tzinfo=TPE)
    return "pending_open" if taipei_now(now) < opens else "filled_wait"


def stop_hit(t: Trade, bars: dict) -> tuple[str, float] | None:
    """停損單是否觸發：生效日（含）與買進成交日（含）起、待收盤時到賣出日（含）止，
    第一根最低價 ≤ 停損的 K 棒 → (那天, min(開盤, 停損))；開盤就跌破＝開盤價出場。沒碰到回傳 None。"""
    if t.locked or t.stop is None or not t.stop_from or t.sell_price is not None or not bars or not bars.get("d"):
        return None
    filled = fill_buy(t.click, bars)
    if not filled:
        return None
    ds, start, end = bars["d"], max(t.stop_from, filled[0]), t.sell_date or bars["d"][-1]
    for i in range(bisect.bisect_left(ds, start), len(ds)):
        if ds[i] > end:
            break
        if float(bars["l"][i]) <= t.stop:
            return ds[i], min(float(bars["o"][i]), t.stop)
    return None


def stop_exit(t: Trade) -> bool:
    """已出場的這筆是停損出場（生效後賣出、賣出價不高於停損；生效後收盤低於停損時盤中必定先碰到停損）。"""
    return (t.stop is not None and bool(t.stop_from) and bool(t.sell_date) and t.sell_price is not None
            and t.sell_date >= t.stop_from and t.sell_price <= t.stop)


def can_cancel(t: Trade, now: datetime, holidays: set[str]) -> bool:
    return status(t, now, holidays) == "pending_open"


def ret_pct(buy: float, sell: float) -> float:
    return round((sell / buy - 1) * 100, 2)


def holding_days(bars: dict, start: str, end: str) -> int:
    ds = bars["d"]
    return bisect.bisect_right(ds, end) - bisect.bisect_left(ds, start)


def combine_tags(tags: list[str]) -> str:
    return "＋".join(tags) if tags else "自選"


def append_note(old: str, new: str) -> str:
    return "；".join(x for x in (old.strip(), new.strip()) if x)


def is_held(trades: list[Trade], code: str) -> bool:
    return any(t.code == code and t.sell_date is None for t in trades)
