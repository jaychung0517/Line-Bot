"""影子掃描的 LINE 通知（獨立模組，由影子掃描 workflow 呼叫；拆開時刪掉 workflow 的 Notify 步驟即可）。

1. R1C1 即時通知：這次掃到、隔天才要進場（狀態「等待隔日」）且還沒通知過的訊號，每天合併成一則。
2. 週報：每週五發一則文字摘要＋雲端硬碟 PDF 連結；週五沒發成（沒觸發或失敗）時，下週第一次執行補發上週的。
3. 「我的觀察清單」試算表第一次建立時，發一則附連結的說明。

狀態檔放在 shadow_out（隨 shadow-signals 分支保存）：notified.csv（已通知的 R1C1）、weekly_sent.txt（已發週報的週）。
用法：python shadow_notify.py --out shadow_out [--drive-parent FOLDER_ID]
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path

import pandas as pd

TRIAL_UNTIL = "2026-12-18"
GITHUB_SUMMARY = "https://github.com/jaychung0517/Line-Bot/blob/shadow-signals/summary.md"
R1C1_REF = "研究期每筆平均 +3.5%"
RULE_TXT = {"R1C1": "R1C1 強勢延續", "R2A": "R2A 低檔爆量（大盤偏弱）", "R2B": "R2B 低檔爆量（中位階）"}


# ---------------------------------------------------------------- 共用
def tw_now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=8)


def _read(p: Path) -> pd.DataFrame:
    return pd.read_csv(p, dtype={"code": str}) if p.exists() and p.stat().st_size else pd.DataFrame()


def _label(today: str) -> str:
    return "［試行］" if today <= TRIAL_UNTIL else ""


def _md(d: str) -> str:
    return f"{int(d[5:7])}/{int(d[8:10])}"


def _pct(x) -> str:
    try:
        x = float(x)
    except (TypeError, ValueError):
        return "—"
    return "—" if pd.isna(x) else f"{x:+.1f}%"


def send_line(message: str) -> bool:
    import requests
    token, user = os.getenv("LINE_CHANNEL_ACCESS_TOKEN"), os.getenv("LINE_USER_ID")
    if not token or not user:
        print("LINE 密鑰未設定，略過推播")
        return False
    ok = True
    for i in range(0, len(message), 4800):
        r = requests.post("https://api.line.me/v2/bot/message/push", timeout=15,
                          headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                          json={"to": user, "messages": [{"type": "text", "text": message[i:i + 4800]}]})
        print("LINE 推播回應碼:", r.status_code)
        ok &= r.status_code == 200
    return ok


# ---------------------------------------------------------------- R1C1
def r1c1_message(out: Path, today: str) -> tuple[str | None, list[str]]:
    """回傳（訊息或 None，這次要標記為已通知的 key）。只通知等待隔日進場的；過期的直接標記不通知。"""
    sig, pos = _read(out / "signals.csv"), _read(out / "positions.csv")
    sent = set(_read(out / "notified.csv").get("key", pd.Series(dtype=str)).astype(str))
    if not len(sig):
        return None, []
    s = sig[sig["rule"] == "R1C1"].copy()
    s["key"] = s["rule"] + "|" + s["code"].astype(str) + "|" + s["date"]
    s = s[~s["key"].isin(sent)]
    if not len(s):
        return None, []
    status = {}
    if len(pos):
        for _, r in pos.iterrows():
            status[f"{r['rule']}|{r['code']}|{r['date']}"] = r["status"]
    live = s[s["key"].map(status).eq("PENDING")]
    if not len(live):
        return None, list(s["key"])
    L = [f"🎯 R1C1 訊號｜{_md(live['date'].max())} 收盤{_label(today)}", ""]
    for _, r in live.sort_values(["date", "code"]).iterrows():
        L.append(f"{r['code']} {r.get('name') if isinstance(r.get('name'), str) else ''} 收 {float(r['t_close']):,.2f}".replace("  ", " "))
    L += ["", "下個交易日開盤 ≤ 這個收盤價才買", "（開高就不買）", "",
          "停損 −10%｜停利 +20%｜最長 40 日", "", f"影子追蹤中；{R1C1_REF}（保守成本）"]
    return "\n".join(L), list(s["key"])


def mark_notified(out: Path, keys: list[str], today: str):
    if not keys:
        return
    old = _read(out / "notified.csv")
    new = pd.DataFrame({"key": keys, "notified": today})
    pd.concat([old, new], ignore_index=True).drop_duplicates("key").to_csv(out / "notified.csv", index=False)


# ---------------------------------------------------------------- 週報
def week_id(d: dt.date) -> str:
    y, w, _ = d.isocalendar()
    return f"{y}-W{w:02d}"


def due_week(today: dt.date, sent: str) -> str | None:
    """週五發本週；週一～週四若上週還沒發（週五沒觸發／失敗）補發上週（第一次上線不補發）。週末不發。"""
    if today.weekday() == 4:
        w = week_id(today)
    elif today.weekday() < 4 and sent:
        w = week_id(today - dt.timedelta(days=7))
    else:
        return None
    return None if sent >= w else w


def _week_range(w: str) -> tuple[str, str]:
    y, n = int(w[:4]), int(w[-2:])
    mon = dt.date.fromisocalendar(y, n, 1)
    return mon.isoformat(), (mon + dt.timedelta(days=4)).isoformat()


def _rule_lines(pos: pd.DataFrame, sig: pd.DataFrame, start: str, end: str) -> list[str]:
    L = []
    for rule, txt in RULE_TXT.items():
        p = pos[pos["rule"] == rule] if len(pos) else pd.DataFrame(columns=["status", "ret_cons", "bench_ew"])
        new = int(((sig["rule"] == rule) & sig["date"].between(start, end)).sum()) if len(sig) else 0
        c, o = p[p["status"] == "CLOSED"], p[p["status"] == "OPEN"]
        L += [f"・{txt}", f"　本週新增 {new} 筆",
              f"　持有中 {len(o)} 筆，平均 {_pct(o['ret_cons'].mean() if len(o) else None)}"]
        if len(c):
            L += [f"　已出場 {len(c)} 筆，勝率 {(c['ret_cons'] > 0).mean():.0%}",
                  f"　平均 {_pct(c['ret_cons'].mean())}（全市場 {_pct(c['bench_ew'].mean())}）"]
        else:
            L.append("　已出場 0 筆")
        L.append("")
    return L[:-1]


def _ext_lines(ext: pd.DataFrame, start: str, end: str) -> list[str]:
    if not len(ext):
        return ["・（尚無資料）"]
    L = []
    for src, p in ext.groupby("source", sort=True):
        ent = p[p["status"].isin(["OPEN", "CLOSED"])]
        new = int(p["date"].between(start, end).sum())
        r5 = pd.to_numeric(ent["ret5"], errors="coerce")
        r20, b20 = pd.to_numeric(ent["ret20"], errors="coerce"), pd.to_numeric(ent["bench20"], errors="coerce")
        L += [f"・{src.replace('主程式｜', '主程式 ')}", f"　本週新增 {new}｜累計 {len(p)}"]
        if r5.notna().any():
            L.append(f"　5日 {_pct(r5.mean())}（{int(r5.notna().sum())} 筆）")
        if r20.notna().any():
            L.append(f"　20日 {_pct(r20.mean())}，全市場 {_pct(b20.mean())}（{int(r20.notna().sum())} 筆）")
        L.append("")
    return L[:-1]


def _index_lines(log: pd.DataFrame, start: str, end: str) -> list[str]:
    if not len(log):
        return ["・（尚無紀錄）"]
    w = log[log["date"].between(start, end)]
    last = log.iloc[-1]
    L = [f"・目前（{_md(last['date'])} 收盤 {last['close']:,.0f}）",
         f"　0050 {last['w_0050']:.0%}｜正2 {last['w_l2']:.0%}｜現金 {last['w_cash']:.0%}"]
    ch = w[w["change"].astype(str).str.lower() == "true"]
    if len(ch):
        for _, r in ch.iterrows():
            L += ["", f"・{_md(r['date'])} 調整", f"　0050 {r['w_0050']:.0%}｜正2 {r['w_l2']:.0%}｜現金 {r['w_cash']:.0%}",
                  f"　{r['reason']}"]
    else:
        L += ["", "・本週沒有調整"]
    return L


def weekly_text(out: Path, w: str, today: str, link: str) -> str:
    start, end = _week_range(w)
    pos, sig, ext, log = (_read(out / f) for f in ("positions.csv", "signals.csv", "ext_positions.csv", "index_log.csv"))
    L = [f"📒 影子週報｜{_md(start)}～{_md(end)}{_label(today)}", "",
         "【大盤 B＋I＋底部】"] + _index_lines(log, start, end)
    L += ["", "【個股規則】報酬為保守成本", ""] + _rule_lines(pos, sig, start, end)
    L += ["", "【主程式選股與我的觀察】", "隔天開盤進場，報酬為保守成本", ""] + _ext_lines(ext, start, end)
    L += _laoyu_lines(out, start, end)
    L += ["", "完整報表（PDF）：", link]
    return "\n".join(L)


def _laoyu_lines(out: Path, start: str, end: str) -> list[str]:
    """老余破底翻：訊號日收盤進場、到一比一賣一半（沒有紀錄檔就不顯示）。"""
    if not (out / "laoyu_positions.csv").exists():
        return []
    try:
        from research_v2.shadow import laoyu_track
        pos = _read(out / "laoyu_positions.csv")
        return ["", "【老余破底翻】收盤進場，一比一先賣一半", ""] + laoyu_track.weekly_lines(pos, start, end)
    except Exception as e:  # noqa: BLE001
        print(f"週報老余段落失敗：{e}")
        return []


def _laoyu_html(out: Path) -> list[str]:
    if not (out / "laoyu_positions.csv").exists():
        return []
    try:
        from research_v2.shadow import laoyu_track as lt
        pos = _read(out / "laoyu_positions.csv")
    except Exception as e:  # noqa: BLE001
        print(f"週報老余 PDF 段落失敗：{e}")
        return []
    H = ["<h2>四、老余破底翻（標準／ICT／互換）</h2>",
         '<p class="note">訊號日收盤進場；停損＝下紅圈；到一比一（右紅圈＋1R）先賣一半，隔天起停損移到進場價＋成本，'
         '剩下一半用下表各種方式出場。停損的單每種出場結果相同。報酬為保守成本。樣本少時「最好的一種」可能只是運氣。</p>']
    for kind, label in lt.LABEL.items():
        rows = [[lt.VARIANT_TXT[v], n, m, "—" if w is None else f"{w:.0%}"] for v, n, m, w in lt.variant_stats(pos, kind)]
        H += [f"<h3>{label}</h3>", _table([("剩下一半的出場", "s"), ("已結束", "n"), ("平均", "p"), ("勝率", "n")], rows)]
        rows = []
        for scope, cb, mk in ((f"符合{lt.COMBO_TXT}", True, None), ("不符合", False, None),
                              (lt.MARKET_TXT, None, True), ("大盤B空頭", None, False),
                              (f"符合組合＋{lt.MARKET_TXT}", True, True)):
            for v, n, m, w in lt.variant_stats(pos, kind, combo=cb, market=mk):
                if v in ("ALL1", "SWING"):
                    rows.append([scope, lt.VARIANT_TXT[v], n, m, "—" if w is None else f"{w:.0%}"])
        H += [f'<p class="note">{label}｜組合標記與大盤 B 多空分開統計（十年回測：組合＋大盤 B 多頭較好，留一半用跌破擺動低點出場）</p>',
              _table([("範圍", "s"), ("出場", "s"), ("已結束", "n"), ("平均", "p"), ("勝率", "n")], rows)]
    if len(pos):
        p = pos[pos["entry_mode"] == "close"].sort_values("date", ascending=False).head(40)
        rows = [[r["date"], lt.LABEL.get(r["pattern"], r["pattern"]), r["code"], r.get("name"),
                 f"{_num(r['entry']):.2f}" if _num(r.get("entry")) is not None else "",
                 f"{_num(r['stop']):.2f}" if _num(r.get("stop")) is not None else "",
                 f"{_num(r['target']):.2f}" if _num(r.get("target")) is not None else "",
                 lt.PHASE_TXT.get(r["phase"], r["phase"]), r.get("ret_ALL1"), r.get("ret_EMA10"),
                 lt.PAUSE_TXT.get(r.get("pause_type"), r.get("pause_type")),
                 "✓" if c else "", "多" if up else ("空" if dn else "")]
                for (_, r), c, up, dn in zip(p.iterrows(), lt._combo_mask(p), lt._flag(p, "market_b", True),
                                             lt._flag(p, "market_b", False))]
        H += ["<h3>最近 40 筆</h3>", _table([("訊號日", "d"), ("型態", "s"), ("代碼", "s"), ("名稱", "s"), ("進場", "n"),
                                           ("停損", "n"), ("目標", "n"), ("狀態", "s"), ("一比一全出", "p"),
                                           ("留一半EMA10", "p"), ("停頓K", "s"), ("組合", "s"), ("大盤", "s")], rows)]
    return H


# ---------------------------------------------------------------- 週報 PDF（Chrome 列印；失敗改 Google 文件轉檔）
STATUS_TXT = {"PENDING": "等待進場", "NO_ENTRY_GAP": "開高未買", "NO_FILL": "未成交", "LIMIT_UP": "漲停未買",
              "OPEN": "持有中", "CLOSED": "已出場", "NO_DATA": "無資料"}
EXT_STATUS = {"PENDING": "等待進場", "OPEN": "追蹤中", "CLOSED": "追蹤中", "NO_DATA": "無資料"}
EXIT_TXT = {"STOP": "停損", "STOP_GAP_OPEN": "停損（跳空）", "STOP_DEFERRED": "停損（延後）", "TARGET": "停利",
            "TARGET_GAP_OPEN": "停利（跳空）", "MAX_HOLD": "滿 40 日", "TIME": "到期", "HOLD_END": "到期"}
RUN_TXT = {"OK": "正常", "NO_TODAY_BAR": "沒有今日行情", "LOW_COVERAGE": "今日行情不足", "MARKET_CLOSED": "休市"}
CSS = """
@page { size: A4; margin: 12mm 10mm; }
body { font-family: 'Noto Sans CJK TC', 'Noto Sans TC', 'Microsoft JhengHei', sans-serif; font-size: 9pt; color: #222; }
h1 { font-size: 16pt; margin: 0 0 4px; } h2 { font-size: 12pt; margin: 16px 0 6px; border-bottom: 2px solid #446; }
h3 { font-size: 10pt; margin: 10px 0 4px; }
p.meta, p.note, ul.note { color: #555; font-size: 8.5pt; margin: 2px 0 6px; }
table { border-collapse: collapse; width: 100%; margin: 4px 0 8px; page-break-inside: auto; }
tr { page-break-inside: avoid; }
th, td { border: 1px solid #bbb; padding: 2px 4px; vertical-align: top; }
th { background: #eef; font-weight: 600; white-space: nowrap; }
td.d, td.n, td.s { white-space: nowrap; } td.n { text-align: right; }
td.pos { color: #b00; } td.neg { color: #070; }
"""


def _esc(x) -> str:
    import html
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return ""
    return html.escape(str(x))


def _num(x):
    try:
        v = float(x)
        return None if pd.isna(v) else v
    except (TypeError, ValueError):
        return None


def _cell(v, kind="s") -> str:
    """kind：d 日期、n 數字（不換行）、p 百分比（紅漲綠跌）、s 短文字（不換行）、t 長文字（可換行）。"""
    if kind == "p":
        x = _num(v)
        if x is None:
            return '<td class="n">—</td>'
        return f'<td class="n {"pos" if x > 0 else "neg" if x < 0 else ""}">{x:+.1f}%</td>'
    cls = {"d": "d", "n": "n", "s": "s", "t": "t"}[kind]
    return f'<td class="{cls}">{_esc(v) or ("" if kind == "t" else "—")}</td>'


def _table(head: list[tuple[str, str]], rows: list[list]) -> str:
    h = "".join(f"<th>{_esc(t)}</th>" for t, _ in head)
    body = "".join("<tr>" + "".join(_cell(v, k) for v, (_, k) in zip(r, head)) + "</tr>" for r in rows)
    return f"<table><thead><tr>{h}</tr></thead><tbody>{body}</tbody></table>"


def _tw(utc) -> str:
    try:
        return pd.Timestamp(utc).tz_convert("Asia/Taipei").strftime("%m/%d %H:%M")
    except Exception:  # noqa: BLE001
        return str(utc or "")


def weekly_html(out: Path, w: str) -> str:
    from research_v2.shadow.run import RESEARCH_REF, RULES
    start, end = _week_range(w)
    pos, sig, ext, log, runs = (_read(out / f) for f in ("positions.csv", "signals.csv", "ext_positions.csv",
                                                           "index_log.csv", "runs.csv"))
    H = [f"<h1>影子週報｜{start}～{end}</h1>"]
    if len(runs):
        r = runs.iloc[-1]
        H.append(f'<p class="meta">最後一次掃描：{_tw(r["run_utc"])}（台灣時間），資料日 {_esc(r["asof"])}，'
                 f'{RUN_TXT.get(r["status"], r["status"])}。報酬一律扣成本（保守：全額手續費＋證交稅＋一檔滑價）；'
                 f'紅色為正、綠色為負。</p>')

    # 一、大盤
    H.append("<h2>一、大盤 B＋I＋底部（最近 20 個交易日）</h2>")
    if len(log):
        rows = []
        for _, r in log.tail(20).iloc[::-1].iterrows():
            ch = str(r["change"]).lower() == "true"
            rows.append([r["date"], f"{r['close']:,.0f}", f"{r['w_0050']:.0%}", f"{r['w_l2']:.0%}", f"{r['w_cash']:.0%}",
                         f"{r['vol20']:.0f}%", r["reason"] if ch else "", r.get("trade_date") if ch else "",
                         r.get("gap_open_vs_close") if ch else None])
        H.append(_table([("日期", "d"), ("加權", "n"), ("0050", "n"), ("正2", "n"), ("現金", "n"), ("波動20", "n"),
                         ("調整原因", "t"), ("成交日", "d"), ("開盤換比收盤換", "p")], rows))
        H.append('<p class="note">「開盤換比收盤換」：調整日隔天用開盤價換股，比回測假設的收盤價換股多賺（正）或少賺（負）的百分點。</p>')
    else:
        H.append('<p class="note">尚無紀錄</p>')

    # 二、個股規則
    H.append("<h2>二、個股規則（影子追蹤）</h2>")
    rows = []
    for rule in RULES:
        p = pos[pos["rule"] == rule] if len(pos) else pd.DataFrame(columns=["status", "ret_cons", "bench_ew"])
        n = int((sig["rule"] == rule).sum()) if len(sig) else 0
        c, o = p[p["status"] == "CLOSED"], p[p["status"] == "OPEN"]
        rows.append([rule, n, len(p[p["status"].isin(["OPEN", "CLOSED"])]), len(c),
                     c["ret_cons"].mean() if len(c) else None, f"{(c['ret_cons'] > 0).mean():.0%}" if len(c) else "—",
                     c["bench_ew"].mean() if len(c) else None, len(o), o["ret_cons"].mean() if len(o) else None])
    H.append(_table([("規則", "s"), ("訊號", "n"), ("已進場", "n"), ("已出場", "n"), ("出場平均", "p"), ("勝率", "n"),
                     ("同期全市場", "p"), ("持有中", "n"), ("持有中平均", "p")], rows))
    H.append('<ul class="note">' + "".join(f"<li><b>{k}</b>：{_esc(v)}。{_esc(RESEARCH_REF[k])}</li>"
                                           for k, v in RULES.items()) + "</ul>")
    if len(pos):
        H.append("<h3>最近 20 筆訊號</h3>")
        rows = []
        for _, r in pos.sort_values("date", ascending=False).head(20).iterrows():
            rows.append([r["date"], r["rule"], r["code"], r.get("name"), STATUS_TXT.get(r["status"], r["status"]),
                         r.get("entry_date"), f"{r['entry_price']:.2f}" if _num(r.get("entry_price")) else "",
                         int(r["days"]) if _num(r.get("days")) is not None else "", r.get("ret_cons"), r.get("bench_ew"),
                         EXIT_TXT.get(r.get("exit_reason"), r.get("exit_reason"))])
        H.append(_table([("訊號日", "d"), ("規則", "s"), ("代碼", "s"), ("名稱", "s"), ("狀態", "s"), ("進場日", "d"),
                         ("進場價", "n"), ("天數", "n"), ("報酬", "p"), ("全市場", "p"), ("出場", "s")], rows))

    # 三、主程式與觀察清單
    H.append("<h2>三、主程式選股與我的觀察（隔天開盤進場）</h2>")
    if len(ext):
        rows = []
        for src, p in ext.groupby("source", sort=True):
            ent = p[p["status"].isin(["OPEN", "CLOSED"])]
            c = ent[ent["r40_status"] == "CLOSED"]
            rc = pd.to_numeric(c["r40_ret_cons"], errors="coerce")
            num = lambda col: pd.to_numeric(ent[col], errors="coerce")  # noqa: E731
            rows.append([src.replace("主程式｜", ""), len(p), len(ent), num("ret5").mean(), num("ret10").mean(),
                         num("ret20").mean(), int(num("ret20").notna().sum()), num("bench20").mean(), len(c),
                         rc.mean() if len(c) else None, f"{(rc > 0).mean():.0%}" if len(c) else "—"])
        H.append(_table([("來源", "s"), ("訊號", "n"), ("已進場", "n"), ("5日", "p"), ("10日", "p"), ("20日", "p"),
                         ("20日筆數", "n"), ("全市場20日", "p"), ("40日規則出場", "n"), ("40日規則平均", "p"),
                         ("勝率", "n")], rows))
        H.append('<p class="note">5／10／20 日：進場後持有固定天數的平均報酬。40 日規則：停損 −10%／停利 +20%／最長 40 日。'
                 '「我的觀察」以外都是主程式盤後（13:35）選出的型態。</p>')
        H.append("<h3>每筆明細（最近 80 筆）</h3>")
        rows = []
        for _, r in ext.sort_values(["date", "source"], ascending=[False, True]).head(80).iterrows():
            if r.get("r40_status") == "CLOSED":
                r40 = f"{EXIT_TXT.get(r.get('r40_reason'), r.get('r40_reason'))} {_num(r['r40_ret_cons']):+.1f}%"
            else:
                r40 = EXT_STATUS.get(r["status"], r["status"])
            rows.append([r["date"], str(r["source"]).replace("主程式｜", ""), r["code"], r.get("name"),
                         f"{r['entry_price']:.2f}" if _num(r.get("entry_price")) else "", r.get("ret5"), r.get("ret10"),
                         r.get("ret20"), r.get("bench20"), r40, r.get("note")])
        H.append(_table([("訊號日", "d"), ("來源", "s"), ("代碼", "s"), ("名稱", "s"), ("進場價", "n"), ("5日", "p"),
                         ("10日", "p"), ("20日", "p"), ("全市場20日", "p"), ("40日規則", "s"), ("備註", "t")], rows))
    else:
        H.append('<p class="note">尚無資料</p>')

    H += _laoyu_html(out)

    # 五、執行紀錄
    if len(runs):
        H.append("<h2>五、最近 10 次掃描</h2>")
        rows = [[_tw(r["run_utc"]), r["asof"], RUN_TXT.get(r["status"], r["status"]),
                 f"{float(r['coverage']):.0%}" if _num(r.get("coverage")) is not None else "—",
                 r["scanned_dates"], r["new_signals"]] for _, r in runs.tail(10).iloc[::-1].iterrows()]
        H.append(_table([("執行（台灣）", "d"), ("資料日", "d"), ("狀態", "s"), ("行情覆蓋率", "n"), ("掃描交易日數", "n"),
                         ("新訊號", "n")], rows))
        H.append('<p class="note">行情覆蓋率：今天抓到收盤行情的股票比例（低於 80% 不產生新訊號）。'
                 '掃描交易日數：這次掃描的交易日數（之前漏掉的日子會補掃）。</p>')
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>影子週報 {w}</title><style>{CSS}</style></head>"
            f"<body>{''.join(H)}</body></html>")


def _chrome() -> str | None:
    import glob
    import shutil
    for c in (os.getenv("CHROME_BIN"), shutil.which("google-chrome"), shutil.which("chromium"),
              shutil.which("chromium-browser"), *sorted(glob.glob("/opt/pw-browsers/chromium-*/chrome-linux*/chrome"))):
        if c and Path(c).exists():
            return c
    return None


def html_to_pdf_bytes(html: str) -> bytes:
    import subprocess
    import tempfile
    chrome = _chrome()
    if not chrome:
        raise RuntimeError("找不到 Chrome")
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / "r.html", Path(d) / "r.pdf"
        src.write_text(html, encoding="utf-8")
        subprocess.run([chrome, "--headless=new", "--no-sandbox", "--disable-gpu", "--no-pdf-header-footer",
                        f"--print-to-pdf={dst}", src.as_uri()], check=True, capture_output=True, timeout=120)
        return dst.read_bytes()


def make_pdf(out: Path, w: str, parent: str | None) -> str:
    if not parent:
        return GITHUB_SUMMARY
    name = f"影子週報_{w}.pdf"
    try:
        from research_v2.shadow import drive
        svc = drive.service_from_env()
        html = weekly_html(out, w)
        try:
            return drive.upload_pdf(svc, html_to_pdf_bytes(html), parent, name)
        except Exception as e:  # noqa: BLE001
            print(f"Chrome 轉 PDF 失敗，改用 Google 文件轉檔：{e}")
            return drive.html_to_pdf(svc, html, parent, name)
    except Exception as e:  # noqa: BLE001
        print(f"週報 PDF 失敗，改附 GitHub 連結：{e}")
        return GITHUB_SUMMARY


# ---------------------------------------------------------------- 觀察清單
def watchlist_message(out: Path) -> str | None:
    p = out / "watchlist_raw.json"
    if not p.exists():
        return None
    info = json.loads(p.read_text(encoding="utf-8"))
    if not info.get("created"):
        return None
    return ("📝 已建立「我的觀察清單」試算表（雲端硬碟 V2_影子掃描 資料夾）\n"
            f"{info.get('link', '')}\n"
            "第一列是欄位名稱，不要改。每看到一檔就在下面新增一列：\n"
            "日期（例：12/4）、代碼（例：2330）、型態／理由（自由寫）、備註（可空白）\n"
            "每個交易日 15:40 讀取，從日期的隔天開盤開始追蹤 5／10／20 日報酬，結果放在週報。")


# ---------------------------------------------------------------- 主流程
def run(out: Path, now: dt.datetime, parent: str | None = None, send=send_line, pdf=make_pdf) -> list[str]:
    today = now.strftime("%Y-%m-%d")
    done = []
    m = watchlist_message(out)
    if m and send(m):
        info = json.loads((out / "watchlist_raw.json").read_text(encoding="utf-8"))
        (out / "watchlist_raw.json").write_text(json.dumps({**info, "created": False}, ensure_ascii=False), encoding="utf-8")
        done.append("watchlist")
    msg, keys = r1c1_message(out, today)
    if msg is None or send(msg):
        mark_notified(out, keys, today)
        if msg:
            done.append(f"r1c1:{len(keys)}")
    sent_p = out / "weekly_sent.txt"
    sent = sent_p.read_text().strip() if sent_p.exists() else ""
    w = due_week(now.date(), sent)
    if os.getenv("RESEND_WEEKLY") == "yes":           # 手動重發本週週報（例如修改排版後確認）
        w = week_id(now.date())
    if w:
        link = pdf(out, w, parent)
        if send(weekly_text(out, w, today, link)):
            sent_p.write_text(w)
            done.append(f"weekly:{w}")
    return done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--drive-parent", default=None)
    a = ap.parse_args()
    print("通知：", run(Path(a.out), tw_now(), a.drive_parent or None))


if __name__ == "__main__":
    main()
