"""每天 15:40 影子掃描順便補模擬下單試算表的價格與產業、檢查停損單（GitHub Actions 執行，沒有 Streamlit）。

用法：PYTHONPATH=training_app python -m sim.fill_job --parent <TW_VOLUME_GDRIVE_FOLDER_ID>
測試表與正式表各跑一次：不存在就跳過（不建立）；表頭還不是模擬下單格式也跳過（4 欄舊表的遷移留給頁面在上線時做）。
9 或 11 欄的表只補寫缺的表頭格（J1:M1 或 L1:M1），不動資料。停損出場算在「補價格」筆數裡。
任何一張失敗只印訊息，不讓整個影子掃描失敗。
"""
from __future__ import annotations

import argparse
import os
from datetime import datetime

from sim.chains import load_chains
from sim.ledger import fill_industry, fill_stop_from, refresh_prices
from sim.prices import fetch_bars, fetch_holidays, fetch_stock_info
from sim.rules import TPE
from sim.sheet import BASE_HEADER, LIVE_NAME, TEST_NAME, drive_and_sheets, ensure_header, open_store

KEYS = ("TW_VOLUME_GDRIVE_CLIENT_ID", "TW_VOLUME_GDRIVE_CLIENT_SECRET", "TW_VOLUME_GDRIVE_REFRESH_TOKEN")


def main(argv=None, services=None, get_bars=None, now: datetime | None = None, info=None, chain_map=None) -> int:
    ap = argparse.ArgumentParser(description="補模擬下單試算表的買入價／賣出價／產業")
    ap.add_argument("--parent", default="", help="TW_VOLUME_GDRIVE_FOLDER_ID")
    args = ap.parse_args(argv)
    now = now or datetime.now(TPE)
    if services is None:
        creds = [os.environ.get(k, "") for k in KEYS]
        if not all(creds) or not args.parent:
            print("模擬下單：沒有 Google 密鑰或資料夾 ID，跳過")
            return 0
        try:
            services = drive_and_sheets(*creds)
        except Exception as e:  # noqa: BLE001
            print(f"模擬下單：Google 連線失敗 {type(e).__name__}: {e}")
            return 0
    drive, sheets = services
    holidays = fetch_holidays(now.year - 1) | fetch_holidays(now.year) | fetch_holidays(now.year + 1)
    if get_bars is None:
        token, today, cache = os.environ.get("FINMIND_TOKEN", ""), now.date().isoformat(), {}

        def get_bars(code: str) -> dict:
            if code not in cache:
                cache[code] = fetch_bars(code, today, token=token)
            return cache[code]

    industries = (info if info is not None else fetch_stock_info(os.environ.get("FINMIND_TOKEN", "")))[1]
    chain_map = load_chains() if chain_map is None else chain_map

    def lookup(code: str) -> tuple[str, str]:
        return industries.get(code, ""), chain_map.get(code, "")

    for mode, name in (("test", TEST_NAME), ("live", LIVE_NAME)):
        try:
            got = open_store(drive, sheets, args.parent, mode, create=False, check_header=False)
            if got is None:
                print(f"{name}：不存在，跳過")
                continue
            store = got[0]
            rows = store.read_rows()
            if not rows or [c.strip() for c in rows[0][:len(BASE_HEADER)]] != BASE_HEADER:
                print(f"{name}：還不是模擬下單格式，跳過")
                continue
            ensure_header(store)   # 9／11 欄 → 13 欄；J–M 已被使用者拿去放別的 → 拋錯、這張跳過
            n_price = refresh_prices(store, now, holidays, get_bars)
            n_ind = fill_industry(store, now.date().isoformat(), lookup)
            fill_stop_from(store, now.date().isoformat(), holidays)   # 手動填的停損：生效日＝下一個交易日
            print(f"{name}：補 {n_price} 筆價格、{n_ind} 筆產業")
        except Exception as e:  # noqa: BLE001 — 一張失敗不影響另一張，也不讓影子掃描失敗
            print(f"{name}：失敗 {type(e).__name__}: {str(e)[:200]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
