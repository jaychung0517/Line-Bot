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
    L = [f"🎯 R1C1 訊號｜{_md(live['date'].max())} 收盤{_label(today)}"]
    for _, r in live.sort_values(["date", "code"]).iterrows():
        L.append(f"{r['code']} {r.get('name') if isinstance(r.get('name'), str) else ''} 收 {float(r['t_close']):,.2f}".replace("  ", " "))
    L += ["明天開盤 ≤ 昨收才買（開高就不買）", "停損 −10%、停利 +20%、最長持有 40 日",
          f"（影子追蹤中；{R1C1_REF}，保守成本）"]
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
        closed = (f"已出場 {len(c)} 筆 勝率 {(c['ret_cons'] > 0).mean():.0%} 平均 {_pct(c['ret_cons'].mean())}"
                  f"（全市場 {_pct(c['bench_ew'].mean())}）" if len(c) else "已出場 0 筆")
        L.append(f"・{txt}：本週新增 {new}｜{closed}｜持有中 {len(o)} 筆 平均 {_pct(o['ret_cons'].mean() if len(o) else None)}")
    return L


def _ext_lines(ext: pd.DataFrame, start: str, end: str) -> list[str]:
    if not len(ext):
        return ["・（尚無資料）"]
    L = []
    for src, p in ext.groupby("source", sort=True):
        ent = p[p["status"].isin(["OPEN", "CLOSED"])]
        new = int(p["date"].between(start, end).sum())
        r5 = pd.to_numeric(ent["ret5"], errors="coerce")
        r20, b20 = pd.to_numeric(ent["ret20"], errors="coerce"), pd.to_numeric(ent["bench20"], errors="coerce")
        part = f"5日 {_pct(r5.mean())}（{int(r5.notna().sum())} 筆）"
        if r20.notna().any():
            part += f"｜20日 {_pct(r20.mean())} vs 全市場 {_pct(b20.mean())}（{int(r20.notna().sum())} 筆）"
        L.append(f"・{src}：本週新增 {new}｜累計 {len(p)}｜{part}")
    return L


def _index_lines(log: pd.DataFrame, start: str, end: str) -> list[str]:
    if not len(log):
        return ["・（尚無紀錄）"]
    w = log[log["date"].between(start, end)]
    last = log.iloc[-1]
    L = [f"・目前：0050 {last['w_0050']:.0%}、正2 {last['w_l2']:.0%}、現金 {last['w_cash']:.0%}"
         f"（{_md(last['date'])} 收盤 {last['close']:,.0f}）"]
    ch = w[w["change"].astype(str).str.lower() == "true"]
    if len(ch):
        for _, r in ch.iterrows():
            L.append(f"・{_md(r['date'])} 調整：0050 {r['w_0050']:.0%}／正2 {r['w_l2']:.0%}／現金 {r['w_cash']:.0%}｜{r['reason']}")
    else:
        L.append("・本週沒有調整")
    return L


def weekly_text(out: Path, w: str, today: str, link: str) -> str:
    start, end = _week_range(w)
    pos, sig, ext, log = (_read(out / f) for f in ("positions.csv", "signals.csv", "ext_positions.csv", "index_log.csv"))
    L = [f"📒 影子週報｜{_md(start)}～{_md(end)}{_label(today)}", "", "【個股規則】報酬為保守成本"]
    L += _rule_lines(pos, sig, start, end)
    L += ["", "【主程式選股與我的觀察】隔天開盤進場"] + _ext_lines(ext, start, end)
    L += ["", "【大盤 B＋I＋底部】"] + _index_lines(log, start, end)
    L += ["", f"完整報表（PDF）：{link}"]
    return "\n".join(L)


def weekly_html(out: Path, w: str) -> str:
    import markdown
    start, end = _week_range(w)
    md = (out / "summary.md").read_text(encoding="utf-8") if (out / "summary.md").exists() else "# 影子掃描成績單\n"
    md += f"\n## 大盤 B＋I＋底部紀錄（{start} 起）\n\n"
    log = _read(out / "index_log.csv")
    if len(log):
        md += "| 日期 | 加權 | 0050 | 正2 | 現金 | 波動20 | 調整原因 | 成交日 | 開盤成交比收盤成交多賺 |\n|---|---:|---:|---:|---:|---:|---|---|---:|\n"
        for _, r in log.tail(30).iloc[::-1].iterrows():
            md += (f"| {r['date']} | {r['close']:,.0f} | {r['w_0050']:.0%} | {r['w_l2']:.0%} | {r['w_cash']:.0%} | "
                   f"{r['vol20']:.0f}% | {r['reason'] if isinstance(r['reason'], str) else ''} | "
                   f"{r['trade_date'] if isinstance(r.get('trade_date'), str) else ''} | "
                   f"{_pct(r.get('gap_open_vs_close')) if isinstance(r['reason'], str) else ''} |\n")
    ext = _read(out / "ext_positions.csv")
    if len(ext):
        md += "\n## 主程式選股與我的觀察：每筆明細（最近 80 筆）\n\n"
        md += "| 訊號日 | 來源 | 代碼 | 名稱 | 備註 | 進場日 | 進場價 | 5日 | 10日 | 20日 | 全市場20日 | 40日規則 |\n|---|---|---|---|---|---|---:|---:|---:|---:|---:|---|\n"
        for _, r in ext.sort_values("date", ascending=False).head(80).iterrows():
            ep = f"{r['entry_price']:.2f}" if pd.notna(r.get("entry_price")) else "—"
            r40 = f"{r['r40_reason']} {_pct(r['r40_ret_cons'])}" if r.get("r40_status") == "CLOSED" else (r.get("r40_status") or "")
            md += (f"| {r['date']} | {r['source']} | {r['code']} | {r['name'] if isinstance(r['name'], str) else ''} | "
                   f"{r['note'] if isinstance(r['note'], str) else ''} | {r['entry_date'] if isinstance(r['entry_date'], str) else '—'} | "
                   f"{ep} | {_pct(r['ret5'])} | {_pct(r['ret10'])} | {_pct(r['ret20'])} | {_pct(r['bench20'])} | {r40} |\n")
    body = markdown.markdown(md, extensions=["tables"])
    css = ("body{font-family:'Noto Sans TC',sans-serif;font-size:10pt}table{border-collapse:collapse}"
           "td,th{border:1px solid #999;padding:2px 4px}th{background:#eee}")
    return f"<html><head><meta charset='utf-8'><style>{css}</style></head><body>{body}</body></html>"


def make_pdf(out: Path, w: str, parent: str | None) -> str:
    if not parent:
        return GITHUB_SUMMARY
    try:
        from research_v2.shadow import drive
        return drive.html_to_pdf(drive.service_from_env(), weekly_html(out, w), parent, f"影子週報_{w}.pdf")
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
