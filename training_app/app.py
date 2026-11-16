"""Compact, private K-line chart practice and separate blind validation."""
import os
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st
from logic import case_financials, is_success, load_gallery, pools, stable_order
from storage import RecordStore

st.set_page_config(page_title="K 線決策訓練", page_icon="📈", layout="wide",
                   initial_sidebar_state="collapsed")

BASE = Path(__file__).resolve().parent
STORE = Path(os.environ.get("TRAINER_DB_PATH", str(BASE / "data" / "training.sqlite3")))
# Local default; private cloud deployments should set TRAINER_DATABASE_URL.
MODES = ["第一階段｜成功組", "第二階段｜失敗組", "第三階段｜進階組",
         "實戰驗收｜匿名混合"]


def db():
    return RecordStore(STORE, str(secret("TRAINER_DATABASE_URL", "")))


@st.cache_data(show_spinner=False)
def parse_gallery(blob):
    return load_gallery(blob)


@st.cache_data(show_spinner=False, ttl=3600)
def load_drive_cases(folder_id, service_account, oauth_user):
    from drive_source import fetch_pilot_zip
    return fetch_pilot_zip(folder_id, service_account=service_account, oauth_user=oauth_user)


def secret(name, default=""):
    try:
        return st.secrets.get(name, os.environ.get(name, default))
    except (FileNotFoundError, KeyError):
        return os.environ.get(name, default)


st.markdown("""
<style>
/* Leave more of the viewport to the 16:9 picture, with responsive controls. */
.block-container {max-width: 1440px; padding: .65rem 1.3rem .7rem !important;}
[data-testid="stVerticalBlock"] {gap: .38rem !important;}
[data-testid="stHeader"] {height: 2rem; background: transparent;}
[data-testid="stAppViewContainer"] {background: var(--background-color);}
h1,h2,h3 {margin: 0 !important; padding: .1rem 0 !important;}
.compact-heading {font-size: clamp(1.35rem,2.3vw,1.9rem);font-weight:700;line-height:1.3;margin-bottom:.25rem;}
.subline {color: #7b8493;font-size:.82rem;}
.case-head {display:flex;justify-content:space-between;align-items:center;
            font-size:.96rem;font-weight:650; padding:.2rem 0;}
div[data-testid="stImage"] {margin:0 auto; padding:0 !important;}
div[data-testid="stImage"] img {width:auto !important;max-width:100% !important;
       height:auto !important;max-height:min(59dvh,680px) !important;object-fit:contain;
       display:block;margin:0 auto;}
div[data-testid="stImage"] > div {display:flex;justify-content:center;}
div[data-testid="stButton"] button {min-height:2.6rem; font-weight:650;}
[data-testid="stProgress"] {margin-top:0 !important;}
.result-bar {padding:.45rem .7rem; border:1px solid #8b8b8b50;border-radius:.5rem;
            font-size:.88rem;line-height:1.45;}
.metric-grid {display:grid;grid-template-columns:repeat(auto-fit,minmax(132px,1fr));
              gap:.45rem;margin:.4rem 0;}
.metric-cell {background:rgba(128,128,128,.08);border-radius:.5rem;padding:.55rem .65rem;}
.metric-cell .key {color:#8a919d;font-size:.78rem;}
.metric-cell .val {font-size:1.13rem;font-weight:700;line-height:1.6;}
@media(max-width:750px){
 .block-container {padding:.4rem .6rem .6rem !important;}
 .compact-heading {font-size:1.3rem;}
 div[data-testid="stImage"] img {max-height:min(53dvh,520px) !important;}
 [data-testid="stVerticalBlock"] {gap:.26rem !important;}
 .metric-grid {grid-template-columns:repeat(2,minmax(0,1fr));}
 .metric-cell .val {font-size:1rem;}
}
</style>""", unsafe_allow_html=True)

st.markdown('<div class="compact-heading">台股 K 線決策訓練 <span style="color:#87909b">｜副線 V1.2</span></div>', unsafe_allow_html=True)
bar1, bar2, bar3 = st.columns([2.5, 1.2, 1.1], gap="small")
with bar1:
    mode = st.selectbox("訓練模式", MODES, label_visibility="collapsed")
with bar2:
    reviewer = st.text_input("學員代號", value="local", placeholder="學員代號",
                             max_chars=48, label_visibility="collapsed").strip()
with bar3:
    zoom = st.toggle("放大圖片", value=False)

if zoom:
    st.markdown("""<style>div[data-testid="stImage"] img {
                 max-height:none !important;}</style>""", unsafe_allow_html=True)

if not reviewer:
    st.warning("請輸入學員代號。")
    st.stop()

try:
    fixed_capital = float(secret("TRAINER_FIXED_CAPITAL_TWD", "60000"))
except (ValueError, TypeError):
    fixed_capital = 60000.0
if not 0 < fixed_capital <= 100000000:
    st.error("固定模擬投入金額設定不正確")
    st.stop()

folder_id = str(secret("TRAINER_DRIVE_FOLDER_ID", "")).strip()
service_account = secret("TRAINER_DRIVE_SERVICE_ACCOUNT_JSON")
oauth_user = {
    "client_id": str(secret("TRAINER_DRIVE_OAUTH_CLIENT_ID", "")).strip(),
    "client_secret": str(secret("TRAINER_DRIVE_OAUTH_CLIENT_SECRET", "")).strip(),
    "refresh_token": str(secret("TRAINER_DRIVE_OAUTH_REFRESH_TOKEN", "")).strip(),
}
oauth_configured = all(oauth_user.values())
oauth_partial = any(oauth_user.values()) and not oauth_configured
zip_bytes = None
source_name = ""
if oauth_partial:
    st.error("Google Drive OAuth Secrets 尚未填齊 Client ID、Client Secret 與 Refresh Token。")
    st.stop()
if folder_id and (oauth_configured or service_account):
    try:
        zip_bytes = load_drive_cases(
            folder_id,
            None if oauth_configured else service_account,
            oauth_user if oauth_configured else None,
        )
        source_name = "私人 Google Drive（OAuth 唯讀，快取一小時）" if oauth_configured else "私人 Google Drive（服務帳號唯讀）"
    except Exception:
        st.warning("Google Drive 自動讀取失敗：請確認 OAuth 授權期限、Drive API、圖庫權限和指定 ZIP。可先手動匯入。")

if zip_bytes is None:
    local_zip = Path(os.environ.get("TRAINER_CASE_ZIP", str(BASE / "data" / "cases16.zip")))
    if local_zip.is_file():
        zip_bytes = local_zip.read_bytes()
        source_name = "本機私人圖庫"
    else:
        already_uploaded = st.session_state.get("case_upload") is not None
        with st.expander("案例來源（已匯入可收合）" if already_uploaded else "匯入 16 案例 ZIP",
                         expanded=not already_uploaded):
            upload = st.file_uploader("選擇私人圖庫 ZIP", type=["zip"],
                                      key="case_upload", label_visibility="collapsed")
        if upload is not None:
            zip_bytes = upload.getvalue()
            source_name = "本次匯入"

if zip_bytes is None:
    st.info("請先匯入既有 16 案例 ZIP；正式部署可設定唯讀 Google Drive 憑證以免手動上傳。")
    st.stop()

try:
    rows, images, dataset_sha = parse_gallery(zip_bytes)
except Exception as exc:
    st.error(f"案例檔案驗證未通過：{exc}")
    st.stop()

all_pools = pools(rows)
pool = all_pools[mode]
validation = mode.startswith("實戰驗收")
scored_mode = validation or mode.startswith("第三階段")
try:
    with db() as conn:
        if scored_mode:
            records = conn.execute(
                """SELECT chart_id, choice, success, median_r FROM decisions
                WHERE reviewer=? AND dataset_sha=? AND mode=?""",
                (reviewer, dataset_sha, mode),
            ).fetchall()
        else:
            records = conn.execute(
                """SELECT chart_id FROM practice_views
                WHERE reviewer=? AND dataset_sha=? AND mode=?""",
                (reviewer, dataset_sha, mode),
            ).fetchall()
except Exception:
    st.error("無法讀取訓練紀錄資料庫。若已設定 PostgreSQL，請確認連線及權限；不會改用暫存資料庫。")
    st.stop()

completed = {r[0]: r for r in records}
identity = (reviewer, mode, dataset_sha)
if st.session_state.get("active_identity") != identity:
    st.session_state["active_identity"] = identity
    st.session_state["reveal_id"] = None

ordered = stable_order(pool, mode)
revealed_id = st.session_state.get("reveal_id")
if revealed_id and revealed_id in {r["chart_id"] for r in pool} and (
        revealed_id in completed if scored_mode else revealed_id not in completed):
    active = next(r for r in ordered if r["chart_id"] == revealed_id)
    showing_reveal = True
else:
    active = next((r for r in ordered if r["chart_id"] not in completed), None)
    showing_reveal = False

st.progress(len(completed) / max(len(pool), 1),
            text=f"{'驗收' if validation else '進階練習' if scored_mode else '學習'} {len(completed)}/{len(pool)} 題 · {source_name}")

if active is None:
    st.success("本模式的案例已全部完成。")
else:
    cid = active["chart_id"]
    label = "複盤" if showing_reveal else "盲看"
    st.markdown(
        f'<div class="case-head"><span>匿名案例 {cid} · {label}</span>'
        f'<span style="font-weight:400;color:#8a919d">{("決策驗收" if validation else "進階決策練習" if scored_mode else "自由觀察")}</span></div>',
        unsafe_allow_html=True,
    )
    st.image(images[(cid, "reveal" if showing_reveal else "blind")],
             use_container_width=True)
    if not showing_reveal:
        if scored_mode:
            a, b = st.columns(2, gap="small")
            answer = None
            with a:
                if st.button("買入", type="primary", use_container_width=True):
                    answer = "BUY"
            with b:
                if st.button("不買", use_container_width=True):
                    answer = "SKIP"
            if answer is not None:
                with db() as conn:
                    conn.execute(
                        """INSERT INTO decisions
                           (reviewer,dataset_sha,mode,chart_id,choice,success,median_r,answered_utc)
                           VALUES(?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING""",
                        (reviewer, dataset_sha, mode, cid, answer,
                         int(is_success(active)), float(active["median_net_R_8mode"]),
                         datetime.now(timezone.utc).isoformat()),
                    )
                st.session_state["reveal_id"] = cid
                st.rerun()
        else:
            if st.button("揭露複盤圖", type="primary", use_container_width=True):
                st.session_state["reveal_id"] = cid
                st.rerun()
    else:
        # Keep the action immediately below the chart in BOTH blind/reveal views.
        # The revealed outcome/caption must not push "下一題" lower than "揭露複盤圖".
        if st.button("下一題", type="primary", use_container_width=True):
            if not scored_mode:
                with db() as conn:
                    conn.execute(
                        """INSERT INTO practice_views
                        (reviewer,dataset_sha,mode,chart_id,viewed_utc)
                        VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING""",
                        (reviewer, dataset_sha, mode, cid,
                         datetime.now(timezone.utc).isoformat()),
                    )
            st.session_state["reveal_id"] = None
            st.rerun()

        # Details follow the action. The reveal image already contains outcome
        # annotations, and this text no longer shifts the primary button.
        fin = case_financials(active, fixed_capital)
        known_pct = (f"{fin['pct']:+.2f}%" if fin["pct"] is not None else "待主線同步")
        known_cash = (f"NT$ {fin['cash']:+,.0f}" if fin["cash"] is not None else "待主線同步")
        choice_text = f"你的判斷：{'買入' if completed[cid][1]=='BUY' else '不買'} · " if scored_mode else ""
        st.markdown(
            f'<div class="result-bar">{choice_text}研究分類：'
            f'{"成功" if is_success(active) else "失敗"} · 八模式淨 R 中位數：'
            f'{float(fin["r"]):+.2f}R · 淨報酬率：{known_pct} · '
            f'固定 NT${fixed_capital:,.0f} 損益：{known_cash}</div>',
            unsafe_allow_html=True,
        )
        if fin["cash_kind"] and "估算" in fin["cash_kind"]:
            st.caption(fin["cash_kind"])
        st.caption(f"股票 {active['code']}／訊號日 {active['T']} · EXPLORATORY_ONLY；僅作案例教學。")

if scored_mode:
    buys = [r for r in records if r[1] == "BUY"]
    wins = sum(r[2] == 1 for r in buys)
    win_rate = f"{wins/len(buys):.1%}" if buys else "樣本不足"
    buy_rate = f"{len(buys)/len(records):.1%}" if records else "樣本不足"
    avg_r = f"{sum(r[3] for r in buys)/len(buys):+.2f}R" if buys else "樣本不足"
    buy_rows = {r["chart_id"]: r for r in pool}
    returns = [case_financials(buy_rows[b[0]], fixed_capital) for b in buys]
    percent_complete = bool(returns) and all(f["pct"] is not None for f in returns)
    cash_complete = bool(returns) and all(f["cash"] is not None for f in returns)
    avg_percent = (f"{sum(f['pct'] for f in returns)/len(returns):+.2f}%"
                   if percent_complete else "待主線同步")
    cash_total = (f"NT$ {sum(f['cash'] for f in returns):+,.0f}"
                  if cash_complete else "待主線同步")
    cash_caption = ("等比例估算，非可成交的正式淨損益"
                    if cash_complete and any("估算" in (f["cash_kind"] or "") for f in returns)
                    else "須採同一策略與成本口徑")
    st.markdown(
        '<div class="metric-grid">'
        f'<div class="metric-cell"><div class="key">已選買入</div><div class="val">{len(buys)}</div></div>'
        f'<div class="metric-cell"><div class="key">買入成功率</div><div class="val">{win_rate}</div></div>'
        f'<div class="metric-cell"><div class="key">買入比例</div><div class="val">{buy_rate}</div></div>'
        f'<div class="metric-cell"><div class="key">八模式 R 中位數平均</div><div class="val">{avg_r}</div></div>'
        f'<div class="metric-cell"><div class="key">買入平均淨報酬率</div><div class="val">{avg_percent}</div></div>'
        f'<div class="metric-cell"><div class="key">買入固定本金損益合計</div><div class="val">{cash_total}</div></div>'
        '</div>', unsafe_allow_html=True,
    )
    st.caption(f"{'實戰驗收首版僅 4 題，不能推論樣本外能力。' if validation else '第三階段屬混合訓練，分數不計入實戰驗收。'}%／元資料：{cash_caption}；需主線提供同一出場策略、成本與成交條件。")
else:
    st.caption("成功組／失敗組只需揭露複盤，不要求交易判斷。進階組混合所有訓練案例並獨立記錄練習成績；驗收保留集不參與訓練。")


if not secret("TRAINER_DATABASE_URL", ""):
    st.caption("目前使用 SQLite；雲端部署重啟可能遺失紀錄。正式跨裝置使用請設定持久化 PostgreSQL。")
