"""模擬下單的動作：買入、取消、賣出、補價格、重置，以及給畫面的交易資料。

每個動作都先重讀試算表、用「日期＋代碼」找列，再寫那一列：使用者手動插列、刪列也不會寫錯列。
寫入失敗的例外原樣往上丟，頁面才能顯示錯誤；規則不允許的動作丟 LedgerError（訊息給使用者看）。
"""
from __future__ import annotations

from datetime import datetime

from sim.rules import (Trade, append_note, can_cancel, combine_tags, fill_buy, fill_sell, holding_days,
                       is_held, next_trading_day, ret_pct, sell_target_date, status, taipei_now)
from sim.sheet import row_to_trade, trade_to_row


class LedgerError(Exception):
    """規則不允許的動作；訊息直接顯示給使用者。"""


def _parse(rows: list[list[str]], today: str) -> list[Trade]:
    got = (row_to_trade(r, i, today) for i, r in enumerate(rows[1:], start=2))
    return [t for t in got if t is not None]


def load_trades(store, today: str) -> list[Trade]:
    return _parse(store.read_rows(), today)


def _today(now: datetime) -> str:
    return taipei_now(now).date().isoformat()


def _find(store, key: tuple[str, str], now: datetime) -> Trade:
    matches = [t for t in load_trades(store, _today(now)) if t.key == tuple(key)]
    if not matches:
        raise LedgerError("試算表裡找不到這筆交易，可能已被刪除，請重新整理")
    return next((t for t in matches if t.sell_date is None), matches[0])


def _with_ret(t: Trade) -> Trade:
    if t.buy_price is not None and t.sell_price is not None:
        t.ret = ret_pct(t.buy_price, t.sell_price)
    return t


def buy(store, code: str, name: str, tags: list[str], note: str, now: datetime) -> Trade:
    if not name:
        raise LedgerError(f"查不到這個股號 {code}，不能買入")
    rows = store.read_rows()
    if is_held(_parse(rows, _today(now)), code):
        raise LedgerError(f"已持有 {code} {name}，賣出後才能再買")
    t = Trade(click=_today(now), code=code, name=name, tag=combine_tags(tags), note=note.strip(), row=len(rows) + 1)
    store.append_row(trade_to_row(t))
    return t


def cancel(store, key: tuple[str, str], now: datetime, holidays: set[str]) -> None:
    t = _find(store, key, now)
    if not can_cancel(t, now, holidays):
        raise LedgerError("已開盤成交，不能取消")
    store.delete_row(t.row)


def sell(store, key: tuple[str, str], note: str, now: datetime, holidays: set[str], bars: dict | None) -> Trade:
    t = _find(store, key, now)
    st = status(t, now, holidays)
    if st == "pending_open":
        raise LedgerError("尚未成交（開盤前），要取消請按取消")
    if t.sell_date:
        raise LedgerError("這筆已賣出")
    t.sell_date = sell_target_date(now, holidays)
    if bars:
        if t.buy_price is None and (got := fill_buy(t.click, bars)):
            t.buy_price = got[1]
        t.sell_price = fill_sell(t.sell_date, bars)
    t.note = append_note(t.note, note)
    store.update_row(t.row, trade_to_row(_with_ret(t)))
    return t


def refresh_prices(store, now: datetime, holidays: set[str], get_bars) -> int:
    """把「待開盤（已過開盤時間）」「待收盤」且 K 棒已出來的補上價格；回傳更新筆數。某檔抓不到就跳過。"""
    todo = [t for t in load_trades(store, _today(now))
            if (t.buy_price is None and status(t, now, holidays) != "pending_open")
            or (t.sell_date and t.sell_price is None)]
    cache: dict[str, dict | None] = {}
    n = 0
    for t in todo:
        if t.code not in cache:
            try:
                cache[t.code] = get_bars(t.code)
            except Exception:  # noqa: BLE001 — 一檔失敗不影響其他檔
                cache[t.code] = None
        bars = cache[t.code]
        if not bars:
            continue
        before = (t.buy_price, t.sell_price)
        if t.buy_price is None and (got := fill_buy(t.click, bars)):
            t.buy_price = got[1]
        if t.sell_date and t.sell_price is None:
            t.sell_price = fill_sell(t.sell_date, bars)
        if (t.buy_price, t.sell_price) != before:
            store.update_row(t.row, trade_to_row(_with_ret(t)))
            n += 1
    return n


def reset(store) -> None:
    store.clear_data()


def _calendar_days(start: str, end: str, holidays: set[str]) -> int | None:
    if end < start:
        return None
    n, d = 1, start
    while (d := next_trading_day(d, holidays)) <= end:
        n += 1
    return n


def trade_views(trades: list[Trade], bars_by_code: dict, now: datetime, holidays: set[str]) -> list[dict]:
    out = []
    for t in trades:
        bars = bars_by_code.get(t.code)
        st = status(t, now, holidays)
        filled = fill_buy(t.click, bars) if bars else None
        buy_date = filled[0] if filled else None
        last = ret = days = None
        if st == "closed":
            last = t.sell_price
            ret = t.ret if t.ret is not None else (ret_pct(t.buy_price, t.sell_price) if t.buy_price else None)
            if bars and buy_date:
                days = holding_days(bars, buy_date, t.sell_date)
            elif t.sell_date:  # 已出場不抓 K 棒：用交易日曆算，從預定成交日起算
                days = _calendar_days(next_trading_day(t.click, holidays), t.sell_date, holidays)
        elif bars and bars["d"]:
            last = float(bars["c"][-1])
            if t.buy_price is not None:
                ret = ret_pct(t.buy_price, last)
            if buy_date:
                days = holding_days(bars, buy_date, t.sell_date or bars["d"][-1])
        out.append({"id": f"{t.click}|{t.code}", "code": t.code, "name": t.name, "tag": t.tag, "note": t.note,
                    "click": t.click, "status": st, "fill_date": next_trading_day(t.click, holidays),
                    "buy_date": buy_date, "buy_price": t.buy_price, "sell_date": t.sell_date,
                    "sell_price": t.sell_price, "last": last, "ret": ret, "days": days})
    return out


def should_handle(event: dict | None, last_seq: int) -> bool:
    """元件每次 rerun 都會回傳上一個動作；只有 seq 變大的才是新動作。"""
    return bool(event) and isinstance(event.get("seq"), int) and event["seq"] > last_seq
