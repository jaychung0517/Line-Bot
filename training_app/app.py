"""App 目錄：型態訓練（train_page.py）與模擬下單（sim_page.py）兩頁，從上方選單切換。"""
import streamlit as st

st.set_page_config(page_title="Line-Bot 研究台", page_icon="📈", layout="wide",
                   initial_sidebar_state="collapsed")

# 上方選單放在固定頁首裡（約 60px）：兩頁的內容都從頁首下方開始；選擇器比各頁自己的 .block-container 設定更具體。
st.markdown("""
<style>
.stApp .block-container {padding-top: 4.1rem !important;}
.stApp [data-testid="stHeader"] {background: var(--background-color) !important;}
</style>
""", unsafe_allow_html=True)
st.navigation([
    st.Page("train_page.py", title="型態訓練", default=True),
    st.Page("sim_page.py", title="模擬下單", url_path="sim"),
], position="top").run()
