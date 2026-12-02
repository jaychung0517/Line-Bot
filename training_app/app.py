"""Compact, private K-line chart practice and separate blind validation."""
import os
from time import perf_counter
from datetime import datetime, timezone
from pathlib import Path

import streamlit as st
from logic import case_financials, is_success, load_gallery, pools, stable_order
from storage import RecordStore, training_db_error_label
from rounds import latest_round, start_round, mark_viewed, case_key, pool_fingerprint, STAGE1
from private_storage_source import BUCKET_NAME, load_private_catalog
from image_prefetch import PrivateImagePrefetcher
from live_gallery import MAX_PACK_BYTES, LiveRenderer, merge_packs
from favorites import (
    FAVORITE_TAGS, add_favorite, remove_favorite, save_favorite_features,
    list_favorites, favorite_tag_options, visible_favorites, favorite_tag_counts,
    favorite_tag_pair_counts, export_private_favorites_csv,
)

st.set_page_config(page_title="K 線決策訓練", page_icon="📈", layout="wide",
                   initial_sidebar_state="collapsed")

BASE = Path(__file__).resolve().parent
STORE = Path(os.environ.get("TRAINER_DB_PATH", str(BASE / "data" / "training.sqlite3")))
# Local default; private cloud deployments should set TRAINER_DATABASE_URL.
MODES = ["第一階段｜成功組", "第二階段｜失敗組", "第三階段｜進階組",
         "實戰驗收｜匿名混合"]


@st.cache_resource(show_spinner=False)
def postgres_connection_pool(db_url):
    # Small shared pool: keep Supabase TCP/TLS sessions for fragment reruns.
    # min_size=0 avoids persistent connections when the free app is idle.
    from psycopg_pool import ConnectionPool
    return ConnectionPool(
        conninfo=db_url, min_size=0, max_size=3, timeout=8,
        kwargs={"connect_timeout": 8},
    )


def db():
    url = str(secret("TRAINER_DATABASE_URL", ""))
    pool_enabled = str(secret("TRAINER_DB_POOL_ENABLED", "true")).lower() not in (
        "0", "false", "off", "no")
    pool = postgres_connection_pool(url) if url and pool_enabled else None
    return RecordStore(STORE, url, pool=pool)


def set_reveal_for_stage1(key):
    # Widget callbacks run before a fragment redraw, eliminating a second rerun.
    st.session_state["reveal_id"] = key


def complete_stage1_question(reviewer, mode, round_no, key):
    # Use the database as the source of truth so refreshing another device
    # immediately sees the same completed items.
    try:
        with db() as conn:
            mark_viewed(conn, reviewer, round_no, key[0], key[1], mode)
    except Exception as exc:
        st.session_state["round_action_error"] = training_db_error_label(exc)
        return
    st.session_state.pop("round_action_error", None)
    st.session_state["reveal_id"] = None


def update_stage1_favorite(reviewer, row, add):
    # The handler is only called from an approved success TRAIN blind chart.
    # No progress/round tables are modified.
    try:
        with db() as conn:
            if add:
                add_favorite(conn, reviewer, row)
            else:
                remove_favorite(conn, reviewer, row)
    except Exception as exc:
        st.session_state["favorite_action_error"] = training_db_error_label(exc)
        return
    st.session_state.pop("favorite_action_error", None)


def save_stage1_pattern_notes(reviewer, row, tags_key, note_key):
    try:
        with db() as conn:
            saved = save_favorite_features(
                conn, reviewer, row,
                st.session_state.get(tags_key, []),
                st.session_state.get(note_key, ""),
            )
            if saved:
                # Called before the fragment redraw: reflect the promoted
                # custom reason among selected tags without a second click.
                latest = list_favorites(conn, reviewer)
                st.session_state[tags_key] = list(
                    latest[case_key(row)]["tags"])
        if not saved:
            st.session_state["favorite_action_error"] = (
                "請先把這張盲看圖加入我的最愛。"
            )
            return
    except ValueError:
        st.session_state["favorite_action_error"] = "辨識特徵或備註格式不正確。"
        return
    except Exception as exc:
        st.session_state["favorite_action_error"] = training_db_error_label(exc)
        return
    st.session_state.pop("favorite_action_error", None)
    st.session_state["favorite_action_saved"] = True


def set_favorites_reveal(key):
    st.session_state["favorites_revealed_key"] = key


def next_favorite_card(count):
    st.session_state["favorite_card_index"] = (
        int(st.session_state.get("favorite_card_index", 0)) + 1
    ) % max(count, 1)
    st.session_state["favorites_revealed_key"] = None


def render_favorite_study(favorites, approved_pool, reviewer):
    """Private *independent* study; no training-round completion writes."""
    available = visible_favorites(approved_pool, favorites)
    st.caption(
        f"我的最愛 {len(available)} 題（只收錄成功 TRAIN 案例）。"
        "這裡的瀏覽不影響本輪 200 題進度。"
    )
    if not available:
        st.info("尚無收藏。回到「本輪訓練」，看盲看圖時點 ☆ 加入我的最愛。")
        return
    current_owner = st.session_state.get("favorite_gallery_owner")
    if current_owner != reviewer:
        st.session_state["favorite_gallery_owner"] = reviewer
        st.session_state["favorite_card_index"] = 0
        st.session_state["favorites_revealed_key"] = None
    index = int(st.session_state.get("favorite_card_index", 0)) % len(available)
    row = available[index]
    key = case_key(row)
    showing = st.session_state.get("favorites_revealed_key") == key
    view = "reveal" if showing else "blind"
    st.markdown(f"**收藏 {index + 1}/{len(available)} · 匿名案例 {row['chart_id']} · {'複盤' if showing else '盲看'}**")
    try:
        if live_active:
            raw, _ = live_renderer.get(row, view)
        elif storage_active:
            raw, _ = storage_image(
                storage_url, storage_key, storage_bucket,
                row[f"{view}_image"], row[f"{view}_sha256"],
            )
        else:
            raw = images[(row["chart_id"], view)]
    except Exception:
        st.error("收藏圖片下載或 SHA256 驗證失敗，未顯示該圖。")
        return
    st.image(raw, use_container_width=True)
    details = favorites[key]
    if showing:
        st.caption(
            f"股票 {row['code']}／訊號日 {row['T']} · "
            "EXPLORATORY_ONLY，僅供研究。"
        )
    if details["tags"]:
        st.caption("盲看辨識特徵：" + "、".join(details["tags"]))
    if details["note"]:
        st.caption("當時觀察：" + details["note"])
    a, b, c = st.columns([2, 1.2, 1.3], gap="small")
    with a:
        if showing:
            st.button("返回盲看圖", on_click=lambda: set_favorites_reveal(None),
                      use_container_width=True)
        else:
            st.button("揭露複盤圖", type="primary",
                      on_click=set_favorites_reveal, args=(key,),
                      use_container_width=True)
    with b:
        st.button("下一個收藏", on_click=next_favorite_card,
                  args=(len(available),), use_container_width=True)
    with c:
        if not showing:
            st.button("★ 移出最愛", on_click=update_stage1_favorite,
                      args=(reviewer, row, False), use_container_width=True)
    with st.expander("最愛案例的辨識特徵統計（描述性，不代表績效優勢）"):
        counts = favorite_tag_counts(favorites, approved_pool)
        if counts:
            st.table([
                {"盲看特徵": tag, "案例數": count,
                 "占收藏案例": f"{count / len(available):.0%}"}
                for tag, count in counts
            ])
            common_pairs = favorite_tag_pair_counts(favorites, approved_pool)
            if common_pairs:
                st.caption("經常一起出現的盲看標籤（人工標註共現）")
                st.table([
                    {"型態組合": f"{a} ＋ {b}", "案例數": n}
                    for (a, b), n in common_pairs[:8]
                ])
        else:
            st.caption("目前尚無主觀特徵標籤。請在盲看圖時為收藏案例標註。")
        st.caption(
            "只有成功案例，沒有與失敗組或全市場事件比較；"
            "因此無法單靠收藏頻率證明選股訊號有效。"
        )
        st.download_button(
            "匯出匿名收藏與辨識特徵 CSV",
            data=export_private_favorites_csv(favorites, approved_pool),
            file_name="stage1_success_favorites_anonymous.csv",
            mime="text/csv",
            use_container_width=True,
        )


@st.cache_data(show_spinner=False)
def parse_gallery(blob):
    return load_gallery(blob)


@st.cache_data(show_spinner=False, ttl=3600)
def load_drive_cases(folder_id, service_account, oauth_user):
    from drive_source import fetch_pilot_zip
    return fetch_pilot_zip(folder_id, service_account=service_account, oauth_user=oauth_user)


@st.cache_data(show_spinner=False, ttl=1800)
def storage_catalog(url, key, bucket):
    return load_private_catalog(url, key, bucket)


@st.cache_resource(show_spinner=False)
def private_image_prefetcher():
    # One bounded, thread-safe in-memory cache shared across Streamlit reruns.
    # Background workers only call the verified private Storage fetcher.
    return PrivateImagePrefetcher()


@st.cache_resource(show_spinner="載入即時繪圖題庫…")
def live_source(path, url, key, bucket, obj, prefix):
    # V2 即時繪圖：案例包只含正規化 K 線資料與結果，不含 PNG。
    # 預設讀取私有 bucket 中 prefix 資料夾內所有 .zip（例如依年份拆檔），合併並去除重複題目。
    # 不設 ttl：只在 App 重新啟動或按「更新題庫」時重新下載，節省 Supabase 流量。
    if path:
        p = Path(path)
        files = sorted(p.glob("*.zip")) if p.is_dir() else [p]
        blobs = (f.read_bytes() for f in files)  # 逐一讀取，避免同時持有全部檔案
    else:
        from private_storage_source import _bytes, list_objects
        names = [obj] if obj else []
        if not names:
            try:
                names = [n for n in list_objects(url, key, bucket, prefix) if n.endswith(".zip")]
            except Exception:
                names = []
        if not names:
            names = [f"{prefix}/live_pack_v1.zip"]
        blobs = (_bytes(url, key, bucket, n, MAX_PACK_BYTES) for n in names)  # 逐一下載解析，降低記憶體峰值
    rows, windows = merge_packs(blobs)
    return rows, LiveRenderer(windows)


def storage_image(url, key, bucket, image_path, image_sha):
    return private_image_prefetcher().get(url, key, bucket, image_path, image_sha)


def prefetch_image(url, key, bucket, row, view):
    # This never emits Streamlit elements or sends bytes to the browser.
    return private_image_prefetcher().prefetch(
        url, key, bucket, row[f"{view}_image"], row[f"{view}_sha256"])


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
# The default release is intentionally only the successful first-stage pool.
# Do not expose failure, boundary, advanced or historical validation until
# the user explicitly approves the next stage. Existing stored records remain.
release_phase = str(secret("TRAINER_RELEASE_PHASE", "stage1")).lower().strip()
if release_phase not in {"stage1", "all"}:
    st.error("TRAINER_RELEASE_PHASE 設定錯誤；可用 stage1 或 all")
    st.stop()
released_modes = MODES[:1] if release_phase == "stage1" else MODES
with bar1:
    mode = st.selectbox("訓練模式", released_modes, label_visibility="collapsed")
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

storage_url = str(secret("TRAINER_SUPABASE_URL", "")).strip()
storage_key = str(secret("TRAINER_STORAGE_SECRET_KEY", "")).strip()
storage_bucket = str(secret("TRAINER_STORAGE_BUCKET", BUCKET_NAME)).strip()
storage_active = False
rows, images = [], {}
source_name = ""

# V2 即時繪圖題庫：TRAINER_GALLERY_SOURCE=live 時啟用；未設定時維持原本 Supabase／Drive 流程。
live_active = False
live_renderer = None
if str(secret("TRAINER_GALLERY_SOURCE", "")).lower().strip() == "live":
    try:
        rows, live_renderer = live_source(
            str(secret("TRAINER_LIVE_PACK_PATH", "")).strip(), storage_url, storage_key,
            storage_bucket, str(secret("TRAINER_LIVE_PACK_OBJECT", "")).strip(),
            str(secret("TRAINER_LIVE_PACK_PREFIX", "live")).strip())
        live_active = True
        source_name = "即時繪圖題庫（V2）"
    except Exception as exc:
        rows = []
        st.warning("即時繪圖題庫讀取失敗，暫時改用原本圖庫：" + str(exc)[:120])

# Private Storage takes priority only after an approved catalog exists.
# Failed rollout does not interrupt the already working Drive OAuth/ZIP path.
if not live_active and storage_url and storage_key:
    try:
        rows = storage_catalog(storage_url, storage_key, storage_bucket)
        storage_active = True
        source_name = "Supabase 私有圖庫（PNG 按需載入）"
    except Exception:
        st.warning("Supabase 私有圖庫尚未就緒，暫時使用既有 Google Drive／ZIP 來源。")

if not storage_active and not live_active:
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
    
    # Existing 16-case source has a stable source-manifest hash already used
    # in PostgreSQL. Keep it to preserve old progress after source migration.
    for record in rows:
        record["dataset_sha"] = dataset_sha

all_pools = pools(rows)
pool = all_pools[mode]
validation = mode.startswith("實戰驗收")
scored_mode = validation or mode.startswith("第三階段")
stage1_round = (mode == STAGE1)
@st.fragment
def render_training():
    # User clicks inside this region do NOT rerun the catalog loader/header.
    round_state = None

    if stage1_round:
        # A round is an explicit, resumable set of at most 200 cards.
        # Old first-version practice_views are read-only historical evidence.
        legacy_seen = None
        round_db_t0 = perf_counter()
        try:
            with db() as conn:
                # Read old data before checking the new tables: a missing migration
                # must NEVER be mistaken for losing the existing 6/6 history.
                legacy_seen = int(conn.execute(
                    """SELECT COUNT(*) FROM practice_views WHERE reviewer=? AND mode=?""",
                    (reviewer, mode),
                ).fetchone()[0])
                round_state = latest_round(conn, reviewer, mode)
            round_db_ms = (perf_counter() - round_db_t0) * 1000
        except Exception as exc:
            st.error("無法載入新訓練輪次：" + training_db_error_label(exc))
            if legacy_seen is not None:
                st.info(f"原本舊版完成紀錄仍可讀取：{legacy_seen} 題。")
            st.info(
                "新版新增兩張 PostgreSQL 輪次資料表，需要先在 Supabase SQL Editor "
                "執行一次安全建表語句（不刪除原有練習紀錄）。"
            )
            st.markdown(
                "[開啟輪次資料表修復說明]"
                "(https://github.com/jaychung0517/Line-Bot/blob/main/"
                "training_app/ROUND_SCHEMA_REPAIR_ZH.md)"
            )
            st.stop()

        st.caption(
            f"目前已發布成功題：{len(pool)} 題 · 舊版完成紀錄：{legacy_seen} 題"
            "（保留不刪除）"
        )
        start_col, refresh_col = st.columns([2.3, 1], gap="small")
        with start_col:
            if st.button(
                f"開始新一輪｜隨機 {min(200, len(pool))} 題",
                type="primary",
                disabled=not pool,
                use_container_width=True,
            ):
                try:
                    with db() as conn:
                        start_round(conn, reviewer, mode, pool)
                except Exception as exc:
                    st.error("無法建立新一輪：" + training_db_error_label(exc))
                    st.caption("舊輪次與原有學習紀錄沒有被清除。")
                    st.stop()
                st.session_state["reveal_id"] = None
                st.rerun()
        with refresh_col:
            if st.button("更新題庫", use_container_width=True):
                if storage_active:
                    storage_catalog.clear()
                if live_active:
                    live_source.clear()
                st.session_state["reveal_id"] = None
                st.rerun()

        # Favorites are read independently so a missing migration can NEVER
        # abort the existing round/training database transaction.
        favorite_items = {}
        favorites_ready = False
        try:
            with db() as conn:
                favorite_items = list_favorites(conn, reviewer)
            favorites_ready = True
        except Exception:
            # No table yet: normal training must continue exactly as before.
            pass
        if str(secret("TRAINER_PERF_DIAGNOSTICS", "false")).lower() in ("1", "true", "on"):
            st.caption(f"PostgreSQL 輪次資料讀取：{round_db_ms:.0f} ms（連線池可關閉測試）")
        if st.session_state.get("round_action_error"):
            st.error("下一題儲存失敗：" + st.session_state["round_action_error"])
        if not pool:
            st.info("尚無可用成功訓練案例，請先確認私有圖庫。")
            st.stop()
        if len(pool) < 200:
            st.info(
                f"目前私有圖庫只有 {len(pool)} 題成功訓練案例。"
                "新增 320 題需先經 Apps Script 驗證並同步到 Supabase；"
                "「開始新一輪」只能從已發布的題庫中選題。"
            )
        if favorites_ready:
            selectable_favorite_tags = favorite_tag_options(favorite_items, pool)
            st.radio(
                "學習檢視", ("本輪訓練", "我的最愛"),
                key="stage1_favorite_view", horizontal=True,
            )
            st.caption(f"★ 已收藏成功案例：{len(visible_favorites(pool, favorite_items))} 題")
            if st.session_state.get("favorite_action_error"):
                st.error("我的最愛操作失敗：" + st.session_state["favorite_action_error"])
            if st.session_state.pop("favorite_action_saved", False):
                st.caption("辨識原因已保存；非空白原因也會自動成為可重複選用的自訂標籤。")
            if st.session_state["stage1_favorite_view"] == "我的最愛":
                render_favorite_study(favorite_items, pool, reviewer)
                return
        else:
            st.caption(
                "「我的最愛」尚未啟用。請先在 Supabase SQL Editor 執行 "
                "training_app/sql/favorites_schema_migration.sql；"
                "原本 326 題訓練不受影響。"
            )
        if round_state is None:
            st.info("按「開始新一輪」後，系統才會隨機產生這一輪的題目。")
            st.stop()
        if round_state["pool_sha256"] != pool_fingerprint(pool):
            st.info("圖庫內容已有更新。你可以完成目前輪次，或按「開始新一輪」改抽最新題庫。")
        by_key = {case_key(r): r for r in pool}
        missing = [item for item in round_state["items"]
                   if (item["dataset_sha"], item["chart_id"]) not in by_key]
        if missing:
            st.error("目前圖庫缺少本輪已指派的案例。請更新題庫或恢復來源，不會跳過未完成題目。")
            st.stop()
        ordered = [by_key[(item["dataset_sha"], item["chart_id"])]
                   for item in round_state["items"]]
        pool_keys = {case_key(r) for r in ordered}
        completed = {
            (item["dataset_sha"], item["chart_id"]): item
            for item in round_state["items"] if item["viewed_utc"]
        }
    else:
        pool_keys = {(r["dataset_sha"], r["chart_id"]) for r in pool}
        try:
            with db() as conn:
                if scored_mode:
                    records = conn.execute(
                        """SELECT dataset_sha, chart_id, choice, success, median_r FROM decisions
                        WHERE reviewer=? AND mode=?""", (reviewer, mode),
                    ).fetchall()
                else:
                    records = conn.execute(
                        """SELECT dataset_sha, chart_id FROM practice_views
                        WHERE reviewer=? AND mode=?""", (reviewer, mode),
                    ).fetchall()
        except Exception:
            st.error("無法讀取訓練紀錄資料庫，請確認 PostgreSQL 連線和權限。")
            st.stop()
        completed = {(r[0], r[1]): r for r in records if (r[0], r[1]) in pool_keys}
        ordered = stable_order(pool, mode)

    # A catalog update does not erase active rounds or reset old practice records.
    import hashlib
    pool_hash = hashlib.sha256(
        repr(sorted(pool_keys)).encode("utf-8")).hexdigest()
    identity = (reviewer, mode, round_state["round_no"] if stage1_round else pool_hash)
    if st.session_state.get("active_identity") != identity:
        st.session_state["active_identity"] = identity
        st.session_state["reveal_id"] = None

    revealed_key = st.session_state.get("reveal_id")
    if revealed_key and revealed_key in pool_keys and (
            revealed_key in completed if scored_mode else revealed_key not in completed):
        active = next(r for r in ordered if (r["dataset_sha"], r["chart_id"]) == revealed_key)
        showing_reveal = True
    else:
        active = next((r for r in ordered
                       if (r["dataset_sha"], r["chart_id"]) not in completed), None)
        showing_reveal = False

    progress_label = (
        f"第 {round_state['round_no']} 輪學習" if stage1_round else
        "驗收" if validation else "進階練習" if scored_mode else "學習"
    )
    st.progress(len(completed) / max(len(ordered), 1),
                text=f"{progress_label} {len(completed)}/{len(ordered)} 題 · {source_name}")

    if active is None:
        st.success("本輪已全部完成！按「開始新一輪」即可重新隨機抽題。" if stage1_round else "本模式的案例已全部完成。" if pool else "本模式目前沒有已驗收的訓練題。")
    else:
        cid = active["chart_id"]
        active_key = (active["dataset_sha"], cid)
        label = "複盤" if showing_reveal else "盲看"
        st.markdown(
            f'<div class="case-head"><span>匿名案例 {cid} · {label}</span>'
            f'<span style="font-weight:400;color:#8a919d">{("決策驗收" if validation else "進階決策練習" if scored_mode else "自由觀察")}</span></div>',
            unsafe_allow_html=True,
        )
        view = "reveal" if showing_reveal else "blind"
        image_t0 = perf_counter()
        image_cache_hit = False
        try:
            if live_active:
                image_bytes, image_cache_hit = live_renderer.get(active, view)
            elif storage_active:
                image_bytes, image_cache_hit = storage_image(
                    storage_url, storage_key, storage_bucket,
                    active[f"{view}_image"], active[f"{view}_sha256"])
            else:
                image_bytes = images[(cid, view)]
        except Exception:
            st.error("圖片下載或 SHA256 驗證失敗，已停止顯示該圖。")
            st.stop()
        image_fetch_ms = (perf_counter() - image_t0) * 1000
        st.image(image_bytes, use_container_width=True)

        # Allow instant cache hits after the learner explicitly clicks reveal/next.
        # Only preload on the server: the pending reveal PNG is NEVER passed to
        # st.image, session_state, a download button or browser before reveal.
        prefetch_enabled = str(secret("TRAINER_PREFETCH_ENABLED", "true")).lower() not in (
            "0", "false", "off", "no")
        if (storage_active or live_active) and stage1_round and prefetch_enabled:
            if not showing_reveal:
                if live_active:
                    live_renderer.prefetch(active, "reveal")
                else:
                    prefetch_image(storage_url, storage_key, storage_bucket, active, "reveal")
            # At most one next blind image; NEVER preload all 200 cases.
            active_pos = next(
                i for i, row in enumerate(ordered)
                if (row["dataset_sha"], row["chart_id"]) == active_key)
            following = next(
                (row for row in ordered[active_pos + 1:]
                 if (row["dataset_sha"], row["chart_id"]) not in completed), None)
            if following is not None:
                if live_active:
                    live_renderer.prefetch(following, "blind")
                else:
                    prefetch_image(storage_url, storage_key, storage_bucket, following, "blind")
        if str(secret("TRAINER_PERF_DIAGNOSTICS", "false")).lower() in ("1", "true", "on"):
            st.caption(
                f"圖片伺服器端取得：{image_fetch_ms:.0f} ms"
                + ("（已快取）" if image_cache_hit else "（未命中快取）")
                + "；此數值不包含網頁重新執行與裝置顯示時間。")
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
                            (reviewer, active["dataset_sha"], mode, cid, answer,
                             int(is_success(active)), float(active["median_net_R_8mode"]),
                             datetime.now(timezone.utc).isoformat()),
                        )
                    st.session_state["reveal_id"] = active_key
                    st.rerun()
            else:
                if stage1_round:
                    if favorites_ready:
                        reveal_col, favorite_col = st.columns(
                            [2.2, 1.4], gap="small")
                        with reveal_col:
                            st.button(
                                "揭露複盤圖", type="primary",
                                use_container_width=True,
                                on_click=set_reveal_for_stage1, args=(active_key,),
                            )
                        with favorite_col:
                            if active_key in favorite_items:
                                st.button(
                                    "★ 已收藏｜移除", use_container_width=True,
                                    on_click=update_stage1_favorite,
                                    args=(reviewer, active, False),
                                )
                            else:
                                st.button(
                                    "☆ 加入我的最愛", use_container_width=True,
                                    on_click=update_stage1_favorite,
                                    args=(reviewer, active, True),
                                )
                        if active_key in favorite_items:
                            # Tag the recognizable shape while it is STILL
                            # blind. No outcome, stock/date or R is in this UI.
                            with st.expander("我的辨識特徵（可選，可多選）"):
                                tags_key = (
                                    f"favorite_tags_{reviewer}_"
                                    f"{active['dataset_sha']}_{cid}"
                                )
                                note_key = (
                                    f"favorite_note_{reviewer}_"
                                    f"{active['dataset_sha']}_{cid}"
                                )
                                st.multiselect(
                                    "盲看時辨識到的型態（包含我的自訂標籤）",
                                    selectable_favorite_tags,
                                    default=favorite_items[active_key]["tags"],
                                    key=tags_key,
                                )
                                st.text_input(
                                    "我容易辨識的原因（會成為可重複選用的標籤，最多180字）",
                                    value=favorite_items[active_key]["note"],
                                    max_chars=180,
                                    placeholder="例如：量縮三週後突破前高",
                                    key=note_key,
                                )
                                st.caption(
                                    "按保存後，這段原因會自動加入標籤，"
                                    "以後的成功案例可以直接選用；"
                                    "建議用簡短、可量化的文字。"
                                )
                                st.button(
                                    "保存辨識特徵", use_container_width=True,
                                    on_click=save_stage1_pattern_notes,
                                    args=(reviewer, active, tags_key, note_key),
                                )
                    else:
                        st.button(
                            "揭露複盤圖", type="primary", use_container_width=True,
                            on_click=set_reveal_for_stage1, args=(active_key,),
                        )
                elif st.button("揭露複盤圖", type="primary", use_container_width=True):
                    st.session_state["reveal_id"] = active_key
                    st.rerun()
        else:
            # Keep the action immediately below the chart in BOTH blind/reveal views.
            # The revealed outcome/caption must not push "下一題" lower than "揭露複盤圖".
            if stage1_round:
                st.button(
                    "下一題", type="primary", use_container_width=True,
                    on_click=complete_stage1_question,
                    args=(reviewer, mode, round_state["round_no"], active_key),
                )
            elif st.button("下一題", type="primary", use_container_width=True):
                if not scored_mode:
                    with db() as conn:
                        conn.execute(
                            """INSERT INTO practice_views
                            (reviewer,dataset_sha,mode,chart_id,viewed_utc)
                            VALUES(?,?,?,?,?) ON CONFLICT DO NOTHING""",
                            (reviewer, active["dataset_sha"], mode, cid,
                             datetime.now(timezone.utc).isoformat()),
                        )
                st.session_state["reveal_id"] = None
                st.rerun()

            # Details follow the action. The reveal image already contains outcome
            # annotations, and this text no longer shifts the primary button.
            fin = case_financials(active, fixed_capital)
            known_pct = (f"{fin['pct']:+.2f}%" if fin["pct"] is not None else "待主線同步")
            known_cash = (f"NT$ {fin['cash']:+,.0f}" if fin["cash"] is not None else "待主線同步")
            choice_text = f"你的判斷：{'買入' if completed[active_key][2]=='BUY' else '不買'} · " if scored_mode else ""
            median_text = f'{float(fin["r"]):+.2f}R' if fin["r"] is not None else "無完整出場"
            st.markdown(
                f'<div class="result-bar">{choice_text}研究分類：'
                f'{"成功" if is_success(active) else "失敗"} · 八模式淨 R 中位數：'
                f'{median_text} · 淨報酬率：{known_pct} · '
                f'固定 NT${fixed_capital:,.0f} 損益：{known_cash}</div>',
                unsafe_allow_html=True,
            )
            if fin["cash_kind"] and "估算" in fin["cash_kind"]:
                st.caption(fin["cash_kind"])
            st.caption(f"股票 {active['code']}／訊號日 {active['T']} · EXPLORATORY_ONLY；僅作案例教學。")

    if scored_mode:
        buys = [r for r in completed.values() if r[2] == "BUY"]
        wins = sum(r[3] == 1 for r in buys)
        win_rate = f"{wins/len(buys):.1%}" if buys else "樣本不足"
        buy_rate = f"{len(buys)/len(completed):.1%}" if completed else "樣本不足"
        avg_r = f"{sum(r[4] for r in buys)/len(buys):+.2f}R" if buys else "樣本不足"
        buy_rows = {(r["dataset_sha"], r["chart_id"]): r for r in pool}
        returns = [case_financials(buy_rows[(b[0], b[1])], fixed_capital) for b in buys]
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

render_training()
