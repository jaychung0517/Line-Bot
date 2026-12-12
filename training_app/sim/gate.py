"""模擬下單頁的兩個小工具（不碰 Streamlit，方便測試）。

- FailGate：外部來源抓失敗（拋 LookupError）後，ttl 秒內同一個 key 不再重抓、直接回傳空值，
  避免來源掛掉時頁面每點一下就等一次逾時。
- Memo：短時間記住試算表讀取結果；寫入後 invalidate，或 force=True 強制重讀。
  快速點不同個股時不會每次都讀試算表（Google 每人每分鐘 60 次讀取上限）。
"""
from __future__ import annotations

import time


class FailGate:
    def __init__(self, ttl: float = 300, clock=time.monotonic):
        self.ttl, self.clock, self.until = ttl, clock, {}

    def call(self, key, fn, empty):
        if self.clock() < self.until.get(key, 0):
            return empty
        try:
            return fn()
        except LookupError:
            self.until[key] = self.clock() + self.ttl
            return empty


class Memo:
    def __init__(self, ttl: float = 20, clock=time.monotonic):
        self.ttl, self.clock, self.key, self.at, self.value = ttl, clock, None, 0.0, None

    def get(self, key, read, force: bool = False):
        if force or key != self.key or self.clock() - self.at > self.ttl:
            self.value, self.key, self.at = read(), key, self.clock()
        return self.value

    def invalidate(self) -> None:
        self.key = None
