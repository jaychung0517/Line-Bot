"""App 目錄：型態訓練（train_page.py）與模擬下單（sim_page.py）兩頁，從上方選單切換。"""
import streamlit as st

st.set_page_config(page_title="Line-Bot 研究台", page_icon="📈", layout="wide",
                   initial_sidebar_state="collapsed")

st.navigation([
    st.Page("train_page.py", title="型態訓練", default=True),
    st.Page("sim_page.py", title="模擬下單", url_path="sim"),
], position="top").run()
