"""大盤策略 B＋I＋底部（不融資）：訊號計算與 LINE 訊息（規格 docs/superpowers/specs/2026-12-03-notify-design.md）。

獨立模組，由主選股程式在盤後那次呼叫 run_from_scanner()；出錯不影響主程式。拿掉主程式最後幾行即可拆開。
規則（與研究 research_index/strategies6.combined_exposure 相同，測試會比對）：
  B：加權指數收盤跌破 EMA60 超過 2% → 全現金；站回 EMA60 以上 2% → 買回。
  I：B 持有且收盤 > EMA200 → 曝險 = 20% ÷ 近 20 日年化波動（1～1.5 倍），與目前差 ≥ 0.2 倍才調整；跌破 EMA200 → 1 倍。
  底部：一年高點跌 ≥ 25% 後收盤站回 EMA20 → 曝險 2 倍；收盤回到前高或跌破這段最低收盤 → 結束。
  曝險 E（1～2 倍）→ 0050 = 2 − E、正 2 = E − 1；E = 0 → 全現金。T 日收盤判斷，下一個交易日開盤調整。
每天用 1999 年以來的完整歷史重算，不依賴狀態檔。
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

NAME = "大盤 B＋I＋底部"
EMA_B, BAND = 60, 0.02
TARGET_VOL, CAP, THRESH = 20.0, 1.5, 0.2
DD, BOTTOM_LEV = 25.0, 2.0
NEAR = 0.02                       # 距離觸發價 2% 以內標示「接近」
TRIAL_UNTIL = "2026-12-18"        # 這天以前訊息標題加「試行」
SENT_FILE = os.getenv("INDEX_SENT_FILE", "index_sent_date.txt")
FINMIND = ("https://api.finmindtrade.com/api/v4/data?dataset=TaiwanStockPrice&data_id=TAIEX"
           "&start_date=1999-01-01&end_date={end}")
MIS_HOME = "https://mis.twse.com.tw/stock/index.jsp"
MIS_API = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp?ex_ch=tse_t00.tw&json=1&delay=0&_={ts}"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"}


# ---------------------------------------------------------------- 訊號計算
def compute(dates, closes) -> pd.DataFrame:
    """逐日狀態：ema、B、I、底部、曝險與配置。dates 為 YYYY-MM-DD 字串。"""
    c = np.asarray(closes, float)
    s = pd.Series(c)
    ema = {n: s.ewm(span=n, adjust=False).mean().to_numpy() for n in (20, 60, 200)}
    vol = (s.pct_change().rolling(20).std() * np.sqrt(252) * 100).to_numpy()
    hi = s.rolling(252, min_periods=1).max().to_numpy()
    n = len(c)
    b = np.empty(n, bool)
    cur = c[0] > ema[EMA_B][0]
    for i in range(n):
        if cur and c[i] < ema[EMA_B][i] * (1 - BAND):
            cur = False
        elif not cur and c[i] > ema[EMA_B][i] * (1 + BAND):
            cur = True
        b[i] = cur
    bull = c > ema[200]
    want = np.where(np.isfinite(vol) & (vol > 0), TARGET_VOL / np.where(vol > 0, vol, np.nan), 1.0)
    want = np.clip(np.where(np.isfinite(want), want, 1.0), 1.0, CAP)
    e_i = np.empty(n)
    cur_e = 1.0
    for i in range(n):
        goal = 0.0 if not b[i] else (want[i] if bull[i] else 1.0)
        regime = i > 0 and (b[i] != b[i - 1] or bull[i] != bull[i - 1])
        if regime or abs(goal - cur_e) >= THRESH - 1e-12:
            cur_e = goal
        e_i[i] = cur_e
    armed_a, on_a = np.zeros(n, bool), np.zeros(n, bool)
    low_a, peak_a = np.full(n, np.nan), np.full(n, np.nan)
    armed = inpos = False
    low = peak = np.nan
    for i in range(n):
        if inpos:
            if c[i] >= peak or c[i] < low:
                inpos = armed = False
        elif armed:
            low = min(low, c[i])
            if c[i] > ema[20][i]:
                inpos, peak = True, hi[i]
        if not inpos and not armed and c[i] <= hi[i] * (1 - DD / 100):
            armed, low = True, c[i]
        armed_a[i], on_a[i] = armed and not inpos, inpos
        low_a[i] = low if (armed or inpos) else np.nan
        peak_a[i] = peak if inpos else np.nan
    expo = np.where(on_a & b, np.maximum(e_i, BOTTOM_LEV), e_i)
    w_l2 = np.clip(expo - 1, 0, 1)
    w_50 = np.where(expo > 1, 2 - expo, expo)
    return pd.DataFrame({"date": list(dates), "close": c, "ema20": ema[20], "ema60": ema[60], "ema200": ema[200],
                         "vol20": vol, "hi252": hi, "b": b, "bull": bull, "want": want, "e_i": e_i,
                         "armed": armed_a, "on": on_a, "low": low_a, "peak": peak_a, "expo": expo,
                         "w_50": w_50, "w_l2": w_l2, "w_cash": 1 - w_50 - w_l2})


def _cross_price(ema_prev: float, span: int, mult: float) -> float:
    """明天收盤 C 使 C = mult × EMA_span(含 C) 的價位：C = mult(1−α)E ÷ (1 − mult·α)。"""
    a = 2 / (span + 1)
    return mult * (1 - a) * ema_prev / (1 - mult * a)


def triggers(st: pd.DataFrame) -> list[dict]:
    """明天收盤的觸發價（依今天狀態），每項：price、dir（>=、> 、<= 或 <）、text、
    tag（短標籤）、dyn（True＝價位每天跟著均線變動，False＝固定價位）。"""
    r = st.iloc[-1]
    c = r["close"]
    out = []
    if r["b"]:
        out.append({"price": _cross_price(r["ema60"], EMA_B, 1 - BAND), "dir": "<", "text": "全部出場（現金）", "tag": "B 出場", "dyn": True})
    else:
        px = _cross_price(r["ema60"], EMA_B, 1 + BAND)
        if r["on"] or (r["armed"] and px > r["ema20"]):
            then, tag = "買 100% 正2（底部加碼）", "買正2"
        else:
            e = r["want"] if px > r["ema200"] else 1.0
            tag = "B 買回"
            then = "買回 100% 0050" if e <= 1 + 1e-9 else f"買回 0050 {_pct(2 - e)}＋正2 {_pct(e - 1)}（依目前波動）"
        out.append({"price": px, "dir": ">=", "text": then, "tag": tag, "dyn": True})
    if r["on"]:
        out.append({"price": r["peak"], "dir": ">=", "text": "回到前高，底部加碼結束（回到 I 的倍數）", "tag": "回前高", "dyn": False})
        out.append({"price": r["low"], "dir": "<", "text": "跌破這段低點，底部加碼取消", "tag": "底部停損", "dyn": False})
    elif r["armed"]:
        txt = "站回 EMA20，底部成立" + ("→ 改成 100% 正2" if r["b"] else "（B 買回時直接 100% 正2）")
        out.append({"price": r["ema20"], "dir": ">", "text": txt, "tag": "底部成立", "dyn": True})
    else:
        lvl = r["hi252"] * (1 - DD / 100)
        if c <= lvl * 1.05:
            out.append({"price": lvl, "dir": "<=", "text": "距一年高點跌滿 25%，開始等待底部確認", "tag": "跌滿25%", "dyn": False})
    if r["b"] and not r["on"]:
        if r["bull"] and r["e_i"] > 1:
            out.append({"price": r["ema200"], "dir": "<", "text": "跌破 EMA200，回到 1 倍（100% 0050）", "tag": "EMA200", "dyn": True})
        elif not r["bull"]:
            out.append({"price": r["ema200"], "dir": ">", "text": f"站上 EMA200，依波動可加到 {r['want']:.2f} 倍", "tag": "EMA200", "dyn": True})
    return out


def _pct(x: float) -> str:
    return f"{x * 100:.0f}%"


def alloc_text(r) -> str:
    if r["expo"] <= 1e-9:
        return "全現金"
    return f"0050 {_pct(r['w_50'])}、正2 {_pct(r['w_l2'])}" + (f"、現金 {_pct(r['w_cash'])}" if r["w_cash"] > 1e-6 else "") \
        + f"（曝險 {r['expo']:.2f} 倍）"


def _since(st: pd.DataFrame, col: str) -> str:
    v = st[col].to_numpy()
    i = len(v) - 1
    while i > 0 and v[i - 1] == v[-1]:
        i -= 1
    return st["date"].iloc[i]


def reason_text(st: pd.DataFrame) -> str:
    p, r = st.iloc[-2], st.iloc[-1]
    why = []
    if p["b"] != r["b"]:
        why.append("站回 EMA60 以上 2%，B 買回" if r["b"] else "跌破 EMA60 超過 2%，B 出場")
    if (p["on"] and p["b"]) != (r["on"] and r["b"]):
        if r["on"] and r["b"]:
            why.append(f"底部條件成立（一年高點跌 ≥25% 後站回 EMA20），加碼到 {BOTTOM_LEV:g} 倍")
        elif r["b"]:
            why.append("回到前高，底部加碼結束" if r["close"] >= (p["peak"] if np.isfinite(p["peak"]) else np.inf)
                       else "跌破這段低點，底部加碼取消")
    if p["bull"] != r["bull"] and r["b"]:
        why.append("站上 EMA200" if r["bull"] else "跌破 EMA200")
    if not why and r["b"] and abs(p["e_i"] - r["e_i"]) > 1e-9:
        why.append(f"波動 {r['vol20']:.1f}%，I 目標倍數由 {p['e_i']:.2f} 調整為 {r['e_i']:.2f}")
    return "；".join(why) or "曝險改變"


def _label(date: str) -> str:
    return f"{int(date[5:7])}/{int(date[8:10])}"


SYM = {">=": "≥", ">": ">", "<": "<", "<=": "≤"}


def messages(st: pd.DataFrame, source: str) -> tuple[str, str | None]:
    """回傳（每日狀態, 需要動作訊息或 None）。st 最後一列為今天。手機閱讀：短行、段落之間空一行。"""
    r = st.iloc[-1]
    trial = "（試行）" if r["date"] <= TRIAL_UNTIL else ""
    L = [f"📊 {NAME}｜{_label(r['date'])} 收盤{trial}", "",
         f"加權 {r['close']:,.0f}",
         f"EMA20 {r['ema20']:,.0f}｜EMA60 {r['ema60']:,.0f}｜EMA200 {r['ema200']:,.0f}", "",
         f"目前配置：{alloc_text(r)}",
         f"B：{'持有中' if r['b'] else '出場中'}（{_label(_since(st, 'b'))} 起）"]
    if r["on"]:
        L.append(f"底部：加碼期間（前高 {r['peak']:,.0f}、停損 {r['low']:,.0f}）")
        if not r["b"]:
            L.append("　B 買回時直接 100% 正2")
    elif r["armed"]:
        L.append(f"底部：已跌滿 25%，等待站回 EMA20（這段低點 {r['low']:,.0f}）")
    else:
        L.append(f"底部：未成立（一年高點 {r['hi252']:,.0f}，距高點 {(r['close'] / r['hi252'] - 1) * 100:.1f}%）")
    lvl = "偏高，I 不加碼" if r["want"] <= 1.0 + 1e-9 else f"I 目標 {r['want']:.2f} 倍"
    L.append(f"波動 {r['vol20']:.1f}%（{lvl}）")
    L.append(f"指數{'站上' if r['bull'] else '低於'} EMA200")
    tr = triggers(st)
    if tr:
        L += ["", "下個交易日收盤："]
        for t in tr:
            near = "⚡接近 " if abs(t["price"] / r["close"] - 1) <= NEAR else ""
            L.append(f"👉 {near}{SYM[t['dir']]} {t['price']:,.0f}")
            L.append(f"　→ {t['text']}")
    L += ["", f"資料：{_label(r['date'])} 收盤（{source}）"]
    status = "\n".join(L)
    if len(st) < 2 or abs(st["expo"].iloc[-1] - st["expo"].iloc[-2]) < 1e-9:
        return status, None
    p = st.iloc[-2]
    A = [f"⚠️ 需要調整｜下一個交易日開盤{trial}", "",
         f"目標配置：{alloc_text(r)}",
         f"原本配置：{alloc_text(p)}", "",
         f"原因：{reason_text(st)}"]
    if tr:
        A += ["", "之後（收盤價）："]
        for t in tr:
            A.append(f"👉 {SYM[t['dir']]} {t['price']:,.0f}")
            A.append(f"　→ {t['text']}")
    return status, "\n".join(A)


# ---------------------------------------------------------------- 資料
def _get_json(url: str, timeout=30, opener=None):
    req = urllib.request.Request(url, headers=UA)
    return json.loads((opener or urllib.request.urlopen)(req, timeout=timeout).read())


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def mis_quote() -> dict | None:
    """證交所 MIS 加權指數最新行情：{date: YYYY-MM-DD, time, close, open, high, low, prev}。

    close 是最新成交值（盤中即時、收盤後為收盤）；prev 是昨收。取不到回 None。"""
    import http.cookiejar
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    try:
        opener.open(urllib.request.Request(MIS_HOME, headers=UA), timeout=10).read()
    except Exception as e:  # noqa: BLE001
        print(f"MIS 首頁連線失敗：{e}")
    for _ in range(3):
        try:
            body = _get_json(MIS_API.format(ts=int(time.time() * 1000)), 15, opener.open)
            row = (body.get("msgArray") or [{}])[0]
            z, d = row.get("z"), str(row.get("d") or "")
            if z not in (None, "", "-") and len(d) == 8:
                return {"date": f"{d[:4]}-{d[4:6]}-{d[6:]}", "time": str(row.get("t") or ""),
                        "close": float(z), "open": _num(row.get("o")), "high": _num(row.get("h")),
                        "low": _num(row.get("l")), "prev": _num(row.get("y"))}
        except Exception as e:  # noqa: BLE001
            print(f"MIS 加權指數失敗：{e}")
        time.sleep(2)
    return None


def mis_today() -> dict | None:
    """證交所 MIS 加權指數最新值：{date: YYYY-MM-DD, close}。"""
    q = mis_quote()
    return {"date": q["date"], "close": q["close"]} if q else None


def load_history(today: str) -> tuple[pd.DataFrame, str]:
    """1999 年以來加權指數日收盤（FinMind；失敗改 Yahoo ^TWII）＋ MIS 今天收盤。回傳（date, close）與來源說明。"""
    src, hist = "", None
    try:
        t = pd.DataFrame(_get_json(FINMIND.format(end=today), 90).get("data", []))
        if len(t):
            hist, src = t[t["close"] > 0][["date", "close"]], "FinMind"
    except Exception as e:  # noqa: BLE001
        print(f"FinMind TAIEX 失敗：{e}")
    if hist is None:
        import yfinance as yf
        y = yf.download("^TWII", start="1999-01-01", progress=False, auto_adjust=False)
        if len(y):
            closes = y["Close"].squeeze()
            hist = pd.DataFrame({"date": pd.DatetimeIndex(y.index).strftime("%Y-%m-%d"), "close": closes.to_numpy()})
            src = "Yahoo"
    if hist is None:
        raise RuntimeError("加權指數歷史資料取得失敗（FinMind、Yahoo 都失敗）")
    hist = hist[hist["date"] <= today]
    m = mis_today()
    if m and m["date"] == today:
        hist = pd.concat([hist[hist["date"] < today], pd.DataFrame([m])], ignore_index=True)
        src += "＋證交所即時行情"
    return hist.sort_values("date").reset_index(drop=True), src


# ---------------------------------------------------------------- 主程式呼叫
def run_from_scanner(send, tw_now: dt.datetime, closure_reason=None, loader=load_history,
                     sent_file: str = SENT_FILE) -> str:
    """主選股程式每次執行最後呼叫。只在交易日 13:30 後、當天尚未發送時計算並推播。回傳執行結果說明。"""
    if os.getenv("ENABLE_INDEX_STRATEGY", "1") != "1":
        return "已關閉（ENABLE_INDEX_STRATEGY）"
    today = tw_now.strftime("%Y-%m-%d")
    if tw_now.weekday() >= 5 or (tw_now.hour, tw_now.minute) < (13, 30):
        return "非盤後時段，略過"
    if closure_reason:
        try:
            if closure_reason(tw_now):
                return "休市，略過"
        except Exception as e:  # noqa: BLE001
            print(f"休市判斷失敗（繼續）：{e}")
    p = Path(sent_file)
    if p.exists() and p.read_text().strip() == today:
        return "今天已發送，略過"
    try:
        hist, src = loader(today)
    except Exception as e:  # noqa: BLE001
        send(f"📊 {NAME}｜{_label(today)}\n今天未計算：{e}")
        return f"資料失敗：{e}"
    if not len(hist) or hist["date"].iloc[-1] != today:
        last = hist["date"].iloc[-1] if len(hist) else "無"
        send(f"📊 {NAME}｜{_label(today)}\n今天未計算：取不到今天的加權指數收盤（最新資料 {last}）。")
        return "沒有今天收盤"
    st = compute(hist["date"], hist["close"])
    status, action = messages(st, src)
    ok = send(status)
    if action:
        ok = send(action) and ok
    if ok:
        p.write_text(today)
    return "已發送" + ("（含調整通知）" if action else "")
