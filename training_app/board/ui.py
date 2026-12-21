"""大盤策略頁畫面元件（無建置步驟的 Streamlit 自訂元件，原始碼在 component/index.html）。"""
from pathlib import Path

import streamlit.components.v1 as components

_component = components.declare_component("index_board", path=str(Path(__file__).resolve().parent / "component"))


def index_board(args: dict, key: str = "index_board"):
    """畫出價位尺與三個收合面板；回傳元件最後一次送回的動作（{type: "pane"|"refresh", pane?, seq}），還沒有動作時是 None。

    args：{"main": logic.board_args(...), "pane": "k"|"c"|"p"|None, "data": 面板資料或 {"error": 文字} 或 None, "ack": 已處理的 seq}"""
    return _component(args=args, key=key, default=None)
