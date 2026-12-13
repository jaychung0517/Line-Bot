"""模擬下單畫面元件（無建置步驟的 Streamlit 自訂元件，原始碼在 component/index.html）。"""
from pathlib import Path

import streamlit.components.v1 as components

_component = components.declare_component("sim_desk", path=str(Path(__file__).resolve().parent / "component"))


def sim_desk(args: dict, key: str = "sim_desk"):
    """畫出整個模擬下單畫面；回傳元件最後一次送回的動作（dict，含 seq），還沒有動作時是 None。"""
    return _component(args=args, key=key, default=None)
