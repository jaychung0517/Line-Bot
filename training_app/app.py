"""Private offline Streamlit UI: blind decision first, reveal only after recording."""
import os
from pathlib import Path
import sqlite3
from datetime import datetime, timezone

import streamlit as st

from logic import is_success, load_gallery, pools, stable_order

st.set_page_config(page_title="台股 K 線決策訓練", page_icon="📈", layout="wide")
st.title("台股 K 線決策訓練｜副線 V1.1")
st.caption("研究用；T 收盤訊號、T+1 假設進場。不是即時選股或投資建議。")

base = Path(__file__).resolve().parent
store = Path(os.environ.get("TRAINER_DB_PATH", str(base / "data" / "training.sqlite3")))
store.parent.mkdir(parents=True, exist_ok=True)


def db():
    conn = sqlite3.connect(store)
    conn.execute("""CREATE TABLE IF NOT EXISTS decisions (
        reviewer TEXT NOT NULL, dataset_sha TEXT NOT NULL, mode TEXT NOT NULL,
        chart_id TEXT NOT NULL, choice TEXT NOT NULL, success INTEGER NOT NULL,
        median_r REAL NOT NULL, answered_utc TEXT NOT NULL,
        PRIMARY KEY(reviewer, dataset_sha, mode, chart_id)
    )""")
    return conn


@st.cache_data(show_spinner=False)
def parse_gallery(uploaded_bytes):
    return load_gallery(uploaded_bytes)


with st.sidebar:
    st.header("訓練設定")
    reviewer = st.text_input("學員代號（本機保存）", value="local", max_chars=48).strip()
    mode = st.radio("選擇模式", [
        "第一階段｜成功組", "第二階段｜成功組", "第二階段｜失敗組",
        "第三階段｜進階組（待擴充）", "實戰驗收｜匿名混合",
    ])
    st.caption("分類訓練不混組；驗收題完全不進入訓練題庫。")

if not reviewer:
    st.warning("請先輸入學員代號。")
    st.stop()

zip_path = os.environ.get("TRAINER_CASE_ZIP", str(base / "data" / "cases16.zip"))
zip_bytes = None
if Path(zip_path).is_file():
    zip_bytes = Path(zip_path).read_bytes()
else:
    upload = st.file_uploader("匯入既有 16 案例 ZIP（只在本次執行環境處理）", type=["zip"])
    if upload is not None:
        zip_bytes = upload.getvalue()

if zip_bytes is None:
    st.info("請從私人 Google Drive 下載 2026-11-16 的 32 張圖案例 ZIP，於上方匯入；也可將檔案放在 training_app/data/cases16.zip。")
    st.stop()

try:
    rows, images, dataset_sha = parse_gallery(zip_bytes)
except Exception as e:
    st.error(f"案例驗證失敗：{e}")
    st.stop()

if mode.startswith("實戰驗收"):
    st.warning("首版驗收只有 4 題，僅供測試互動流程。已見過的案例不算真正樣本外，也不足以宣稱交易能力。")

pool = pools(rows)[mode]
if not pool:
    st.info("此階段尚無普通、邊界、洗盤或偽成功的已驗證案例。擴充圖庫後再開放。")
    st.stop()

order = stable_order(pool, mode)
row_by_id = {r["chart_id"]: r for r in rows}
with db() as conn:
    completed = conn.execute(
        "SELECT chart_id, choice, success, median_r FROM decisions WHERE reviewer=? AND dataset_sha=? AND mode=?",
        (reviewer, dataset_sha, mode),
    ).fetchall()
decisions = {r[0]: r for r in completed}

if st.session_state.get("mode_identity") != (reviewer, mode, dataset_sha):
    st.session_state["mode_identity"] = (reviewer, mode, dataset_sha)
    st.session_state["reveal_id"] = None

selected = [r for r in order if r["chart_id"] not in decisions]
revealed = st.session_state.get("reveal_id")
if revealed and revealed in decisions and revealed in {r["chart_id"] for r in pool}:
    active = row_by_id[revealed]
    showing_reveal = True
elif selected:
    active = selected[0]
    showing_reveal = False
else:
    active = None
    showing_reveal = False

st.progress(len(decisions) / len(pool), text=f"本模式已完成 {len(decisions)} / {len(pool)} 題")
if active is not None:
    chart_id = active["chart_id"]
    st.subheader(f"匿名案例 {chart_id}")
    if not showing_reveal:
        st.image(images[(chart_id, "blind")], use_container_width=True)
        left, right = st.columns(2)
        answer = None
        with left:
            if st.button("買入", type="primary", use_container_width=True):
                answer = "BUY"
        with right:
            if st.button("不買", use_container_width=True):
                answer = "SKIP"
        if answer is not None:
            with db() as conn:
                conn.execute(
                    "INSERT OR IGNORE INTO decisions VALUES(?,?,?,?,?,?,?,?)",
                    (reviewer, dataset_sha, mode, chart_id, answer,
                     int(is_success(active)), float(active["median_net_R_8mode"]),
                     datetime.now(timezone.utc).isoformat()),
                )
            st.session_state["reveal_id"] = chart_id
            st.rerun()
    else:
        choice = decisions[chart_id][1]
        label = "成功" if is_success(active) else "失敗"
        st.info(f"你的決定：{'買入' if choice == 'BUY' else '不買'}｜歷史探索分類：{label}｜八出場模式淨 R 中位數：{float(active['median_net_R_8mode']):+.2f}R")
        st.image(images[(chart_id, "reveal")], use_container_width=True)
        st.caption(f"代碼：{active['code']}｜T 日：{active['T']}｜EXPLORATORY_ONLY；並非正式可實現交易績效。")
        if st.button("下一題", type="primary", use_container_width=True):
            st.session_state["reveal_id"] = None
            st.rerun()
else:
    st.success("這一模式的案例已全部完成。")

st.divider()
st.subheader("決策統計（只以買入為主要績效分母）")
buys = [r for r in completed if r[1] == "BUY"]
wins = sum(r[2] == 1 for r in buys)
c1, c2, c3, c4 = st.columns(4)
c1.metric("選擇買入", len(buys))
c2.metric("買入成功率", f"{wins/len(buys):.1%}" if buys else "樣本不足")
c3.metric("買入比例", f"{len(buys)/len(completed):.1%}" if completed else "樣本不足")
c4.metric("買入案例八模式中位 R 均值", f"{sum(r[3] for r in buys)/len(buys):+.2f}R" if buys else "樣本不足")
st.caption("買入成功率＝買入且屬成功組／全部選擇買入；中位 R 均值是案例摘要，並非單一策略或投資組合回報。")
st.caption("資料只存本機 SQLite，不會寫入主線、LINE 或交易系統。重新整理後可使用相同學員代號繼續。")
