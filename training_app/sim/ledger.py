"""模擬下單的動作：買入、取消、賣出、補價格、重置，以及給畫面的交易資料。

每個動作都先重讀試算表、用「日期＋代碼」找列，再只寫那一列會變動的格：
使用者手動插列、刪列也不會寫錯列，其他欄位的手動修改也不會被蓋掉。
表頭被改過（例如插了一欄）就整張不讀不寫；價格／日期欄被改成認不出來的內容（locked）就那一列不寫。
寫入失敗的例外原樣往上丟，頁面才能顯示錯誤；規則不允許的動作丟 LedgerError（訊息給使用者看）。
"""
from __future__ import annotations

from datetime import date, datetime

from sim.rules import (Trade, append_note, can_cancel, combine_tags, fill_buy, fill_sell, holding_days,
                       is_held, next_trading_day, ret_pct, sell_target_date, status, taipei_now)
from sim.sheet import HEADER, row_to_trade, trade_to_row

STALE_DAYS = 20   # 最後一根 K 棒比今天早超過這麼多天 → 視為下市／停牌，不能買（春節休市約 11 天）
BUY_COL, SELL_COL, IND_COL = 5, 4, 9   # 補價格寫 F:K；賣出寫 E:K（含備註，J/K 原樣寫回）；補產業寫 J:K


class LedgerError(Exception):
    """規則不允許的動作；訊息直接顯示給使用者。"""


class ReadOnlyStore:
    """設定了試算表卻打不開時用：可以讀（空的），任何寫入都拒絕，不讓動作落到看不見的地方。"""

    def __init__(self, store, reason: str):
        self.store, self.reason = store, reason

    def read_rows(self):
        return self.store.read_rows()

    def _refuse(self, *a, **k):
        raise LedgerError(self.reason)

    append_row = update_row = update_range = delete_row = clear_data = write_header = insert_column = _refuse


def _parse(rows: list[list[str]], today: str) -> list[Trade]:
    head = [str(c).strip() for c in rows[0][:len(HEADER)]] if rows else []
    if head != HEADER:
        raise LedgerError("試算表表頭被改過（例如插入或刪除了欄位），為了不寫錯欄，暫停讀寫。"
                          f"請把第一列前 {len(HEADER)} 欄恢復成：{'、'.join(HEADER)}（第 L 欄以後可以自由加）")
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
    t = next((t for t in matches if t.sell_date is None), matches[0])
    if t.locked:
        raise LedgerError("這一列的價格或日期在試算表被手動改成認不出來的內容，請先在試算表修正，這次沒有寫入")
    return t


def _with_ret(t: Trade) -> Trade:
    t.ret = ret_pct(t.buy_price, t.sell_price) if t.buy_price is not None and t.sell_price is not None else None
    return t


def _fill(t: Trade, bars: dict) -> None:
    """用 K 棒補買入價、賣出價。賣出日不早於實際買進那天（臨時休市、假日表沒列到時會發生）。"""
    got = fill_buy(t.click, bars)
    if t.buy_price is None and got:
        t.buy_price = got[1]
    if t.sell_date and t.sell_price is None:
        if got and t.sell_date < got[0]:
            t.sell_date = got[0]
        t.sell_price = fill_sell(t.sell_date, bars)


def buy(store, code: str, name: str, tags: list[str], note: str, now: datetime, bars: dict | None = None,
        industry: str = "", chain: str = "") -> Trade:
    """bars 有給就檢查：沒有 K 棒或最後一根太舊（下市、停牌）不能買。industry／chain 寫進 J／K 欄。"""
    if not name:
        raise LedgerError(f"查不到這個股號 {code}，不能買入")
    today = _today(now)
    if bars is not None:
        if not bars.get("d"):
            raise LedgerError(f"查不到 {code} {name} 的股價資料，不能買入")
        if (date.fromisoformat(today) - date.fromisoformat(bars["d"][-1])).days > STALE_DAYS:
            raise LedgerError(f"{code} {name} 近期沒有交易資料（最後一筆 {bars['d'][-1]}，可能已下市或停牌），不能買入")
    rows = store.read_rows()
    if is_held(_parse(rows, today), code):
        raise LedgerError(f"已持有 {code} {name}，賣出後才能再買")
    t = Trade(click=today, code=code, name=name, tag=combine_tags(tags), note=note.strip(), row=len(rows) + 1,
              industry=industry, chain=chain)
    store.append_row(trade_to_row(t))
    return t


def cancel(store, key: tuple[str, str], now: datetime, holidays: set[str]) -> None:
    t = _find(store, key, now)
    if not can_cancel(t, now, holidays):
        raise LedgerError("已開盤成交，不能取消")
    store.delete_row(t.row)


def sell(store, key: tuple[str, str], note: str, now: datetime, holidays: set[str], bars: dict | None) -> Trade:
    t = _find(store, key, now)
    if status(t, now, holidays) == "pending_open":
        raise LedgerError("尚未成交（開盤前），要取消請按取消")
    if t.sell_date:
        raise LedgerError("這筆已賣出")
    t.sell_date = sell_target_date(now, holidays)
    if bars:
        _fill(t, bars)
    t.note = append_note(t.note, note)
    store.update_range(t.row, SELL_COL, trade_to_row(_with_ret(t))[SELL_COL:])
    return t


def needs_price(t: Trade, now: datetime, holidays: set[str]) -> bool:
    return not t.locked and ((t.buy_price is None and status(t, now, holidays) != "pending_open")
                             or bool(t.sell_date and t.sell_price is None))


def refresh_prices(store, now: datetime, holidays: set[str], get_bars) -> int:
    """把「待開盤（已過開盤時間）」「待收盤」且 K 棒已出來的補上價格；回傳更新筆數。

    先把要的 K 線都抓完（可能很慢），再重讀試算表、依「日期＋代碼」找列寫入，
    抓 K 線期間使用者刪列、插列、重置都不會寫錯列。某檔抓不到就跳過。
    """
    today = _today(now)
    codes = sorted({t.code for t in load_trades(store, today) if needs_price(t, now, holidays)})
    bars_by_code = {}
    for code in codes:
        try:
            bars_by_code[code] = get_bars(code)
        except Exception:  # noqa: BLE001 — 一檔失敗不影響其他檔
            continue
    if not any(bars_by_code.values()):
        return 0
    n = 0
    for t in load_trades(store, today):
        bars = bars_by_code.get(t.code)
        if not bars or not needs_price(t, now, holidays):
            continue
        before = (t.buy_price, t.sell_date, t.sell_price)
        _fill(t, bars)
        if (t.buy_price, t.sell_date, t.sell_price) != before:
            store.update_range(t.row, BUY_COL, trade_to_row(_with_ret(t))[BUY_COL:])
            n += 1
    return n


def _industry_fill(t: Trade, lookup) -> tuple[str, str] | None:
    """產業、產業鏈各自只補空白的那格（已有內容一律不覆寫）；沒有可補的、改壞（locked）的列回傳 None。"""
    if t.locked or (t.industry and t.chain):
        return None
    ind, ch = lookup(t.code)
    new = (t.industry or ind or "", t.chain or ch or "")
    return new if new != (t.industry, t.chain) else None


def needs_industry(t: Trade, lookup) -> bool:
    return _industry_fill(t, lookup) is not None


def fill_industry(store, today: str, lookup) -> int:
    """產業、產業鏈空白的格子補上 lookup(code) → (產業, 產業鏈)；查不到的留白下次再補，改壞（locked）的列不寫。
    回傳寫入筆數。lookup 只查記憶體裡的對照表，讀完就寫，不必像補價格那樣重讀。"""
    n = 0
    for t in load_trades(store, today):
        if (new := _industry_fill(t, lookup)) is not None:
            t.industry, t.chain = new
            store.update_range(t.row, IND_COL, trade_to_row(t)[IND_COL:])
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
            if t.sell_date and bars and buy_date:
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
                    "sell_price": t.sell_price, "last": last, "ret": ret, "days": days, "locked": t.locked,
                    "industry": t.industry, "chain": t.chain})
    return out


def should_handle(event: dict | None, last_seq: int) -> bool:
    """元件每次 rerun 都會回傳上一個動作；只有 seq 變大的才是新動作。"""
    return bool(event) and isinstance(event.get("seq"), int) and event["seq"] > last_seq
