"""App 目錄：型態訓練（train_page.py）、模擬下單（sim_page.py）與大盤策略（index_page.py）三頁，從上方選單切換。"""
import faulthandler

import streamlit as st

# 程式若在 C 擴充套件層當掉（例如日誌只剩「malloc(): … corrupted」然後 Aborted），把每個執行緒當時的 Python 呼叫堆疊印進日誌，才查得出是哪段程式。
faulthandler.enable()

st.set_page_config(page_title="Line-Bot 研究台", page_icon="📈", layout="wide",
                   initial_sidebar_state="collapsed")

# 上方選單放在固定頁首裡（約 60px）：兩頁的內容都從頁首下方開始；選擇器比各頁自己的 .block-container 設定更具體。
st.markdown("""
<style>
.stApp .block-container {padding-top: 4.1rem !important;}
/* 頁首預設透明，捲動時下面的內容會透出來：沿著頁首往上的每一層繼承 .stApp 的底色（淺色、深色主題都對）。 */
.stApp [data-testid="stAppViewContainer"],
.stApp [data-testid="stAppViewContainer"] > div:has(> [data-testid="stHeader"]),
.stApp [data-testid="stHeader"] {background-color: inherit !important;}
</style>
""", unsafe_allow_html=True)
st.navigation([
    st.Page("train_page.py", title="型態訓練", default=True),
    st.Page("sim_page.py", title="模擬下單", url_path="sim"),
    st.Page("index_page.py", title="大盤策略", url_path="index"),
], position="top").run()
