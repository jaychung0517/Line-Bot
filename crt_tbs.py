"""CRT + TBS：單日長黑／連續五根日 K 合成長黑；只讀當前及更早的 K。

使用者指定的預設 TBS 是當日 Low 跌破 CRT Low，當日 Close 收復 CRT Low。
研究報告另外提出「前日實體收破、後日收復」的 body 模式，作為可選參數，
不是本檔預設，避免悄悄更改用戶定義。
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from typing import Any

import numpy as np
import pandas as pd


@dataclass(frozen=True)
class CRTConfig:
    valid_days: int = 3
    min_body_pct: float = 0.05
    min_body_range_ratio: float = 0.60
    max_close_from_low_ratio: float = 0.30
    max_lower_wick_body_ratio: float = 0.35
    min_falling_closes_in_five: int = 3
    require_green_reclaim: bool = False  # 使用者未要求必須收紅
    min_reclaim_close_position: float = 0.55
    max_sweep_depth_to_range: float = 0.35
    stop_buffer_pct: float = 0.002
    tbs_mode: str = "wick"  # wick: 同日刺破收回；body: 前日收破、今日收回
    reject_previous_sweep: bool = True


DEFAULT = CRTConfig()


def normalize_ohlcv(frame: pd.DataFrame) -> pd.DataFrame:
    """接受 Yahoo OHLCV 和 FinMind date/open/max/min/close/Trading_Volume。"""
    if frame is None or frame.empty:
        return pd.DataFrame(columns=["Open", "High", "Low", "Close", "Volume"])
    df = frame.copy()
    if not isinstance(df.index, pd.DatetimeIndex):
        date_col = next((c for c in df.columns if str(c).lower() in {"date", "datetime"}), None)
        if date_col is None:
            raise ValueError("缺少 DatetimeIndex 或 date 欄位")
        df.index = pd.to_datetime(df.pop(date_col), errors="coerce")
    if df.index.tz is not None:
        df.index = df.index.tz_localize(None)
    aliases = {
        "open": "Open", "high": "High", "max": "High", "low": "Low",
        "min": "Low", "close": "Close", "volume": "Volume", "trading_volume": "Volume",
    }
    mapping = {c: aliases[str(c).lower()] for c in df.columns if str(c).lower() in aliases}
    df = df.rename(columns=mapping)
    df = df.loc[:, ~df.columns.duplicated(keep="last")]
    required = ["Open", "High", "Low", "Close", "Volume"]
    if not set(required).issubset(df):
        raise ValueError(f"OHLCV 欄位不足，缺少 {sorted(set(required) - set(df))}")
    df = df[required].apply(pd.to_numeric, errors="coerce")
    df = df.loc[~df.index.isna()].dropna(subset=required).sort_index()
    df = df.loc[~df.index.duplicated(keep="last")]
    valid = (
        (df[["Open", "High", "Low", "Close"]] > 0).all(axis=1)
        & (df["High"] >= df[["Open", "Close", "Low"]].max(axis=1))
        & (df["Low"] <= df[["Open", "Close", "High"]].min(axis=1))
        & (df["Volume"] >= 0)
    )
    return df.loc[valid]


def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    out = normalize_ohlcv(df)
    out["MA5"] = out["Close"].rolling(5).mean()
    out["MA10"] = out["Close"].rolling(10).mean()
    out["MA20"] = out["Close"].rolling(20).mean()
    out["VolMA5"] = out["Volume"].rolling(5).mean()
    out["VolMA20"] = out["Volume"].rolling(20).mean()
    return out


def _zone(window: pd.DataFrame, cfg: CRTConfig, five: bool) -> dict[str, Any] | None:
    if len(window) != (5 if five else 1):
        return None
    o = float(window["Open"].iloc[0]); c = float(window["Close"].iloc[-1])
    h = float(window["High"].max()); l = float(window["Low"].min())
    body = o - c; rng = h - l
    if o <= 0 or rng <= 0 or body <= 0:
        return None
    falls = int((window["Close"].diff() < 0).sum()) if five else 0
    lower_wick = c - l
    checks = {
        "black_body": body > 0,
        "body_drop": body / o >= cfg.min_body_pct,
        "body_in_range": body / rng >= cfg.min_body_range_ratio,
        "close_near_low": (c - l) / rng <= cfg.max_close_from_low_ratio,
        "short_lower_wick": lower_wick / body <= cfg.max_lower_wick_body_ratio,
        "descending_days": not five or falls >= cfg.min_falling_closes_in_five,
    }
    if not all(checks.values()):
        return None
    return {
        "crt_high": h, "crt_low": l, "crt_mid": (h + l) / 2,
        "body_pct": body / o, "body_range_ratio": body / rng,
        "formation_start": window.index[0].date().isoformat(),
        "formation_date": window.index[-1].date().isoformat(),
        "anchor_checks": checks,
    }


def _signal_id(strategy: str, formation_date: str, signal_date: str) -> str:
    return hashlib.sha256(f"{strategy}:{formation_date}:{signal_date}".encode()).hexdigest()[:20]


def detect_crt_tbs(
    df: pd.DataFrame,
    mode: str = "single",
    confirm_time: str = "close",
    config: CRTConfig = DEFAULT,
    estimated_volume: float | None = None,
) -> dict[str, Any]:
    """回傳 signal=True/False 及檢核說明；所有值均只取 df 中已有日 K。

    五日模式按連續 5 個「交易日 K」合併，非強制星期一至五；
    當日訊號 K 永不算進合併 K。若最後一根為盤中 K，須傳入 intraday。
    """
    if mode not in {"single", "five"}:
        raise ValueError("mode 必須是 single 或 five")
    if confirm_time not in {"intraday", "close"}:
        raise ValueError("confirm_time 必須是 intraday 或 close")
    if config.tbs_mode not in {"wick", "body"}:
        raise ValueError("tbs_mode 必須是 wick 或 body")
    x = normalize_ohlcv(df)
    strategy = "crt_tbs_single" if mode == "single" else "crt_tbs_five"
    base: dict[str, Any] = {
        "signal": False, "strategy": strategy, "mode": mode,
        "status": "provisional" if confirm_time == "intraday" else "confirmed",
        "checks": {}, "failure_reasons": [],
    }
    min_bars = (5 if mode == "five" else 1) + 1
    if len(x) < min_bars:
        return {**base, "failure_reasons": ["歷史日K不足"]}
    current = x.iloc[-1]
    last_date = x.index[-1].date().isoformat()
    now_close = float(current.Close)
    now_low = float(current.Low)
    best: dict[str, Any] | None = None
    fail_reasons: set[str] = set()
    for offset in range(1, max(1, config.valid_days) + 1):
        end = len(x) - 1 - offset
        start = end - (4 if mode == "five" else 0)
        if start < 0:
            continue
        z = _zone(x.iloc[start:end + 1], config, five=(mode == "five"))
        if z is None:
            fail_reasons.add("前置長黑K未達門檻")
            continue
        lo = z["crt_low"]; hi = z["crt_high"]
        width = hi - lo
        between = x.iloc[end + 1:-1]
        checks: dict[str, bool] = {
            "anchor_quality": True,
            "reclaim_above_crt_low": now_close > lo,
            "reclaim_green": (float(current.Close) > float(current.Open)) or not config.require_green_reclaim,
            "reclaim_close_location_ok": (now_close - now_low) / max(float(current.High - current.Low), 1e-10)
            >= config.min_reclaim_close_position,
            "sweep_depth_ok": (lo - min(lo, now_low)) / width <= config.max_sweep_depth_to_range,
        }
        if config.tbs_mode == "wick":
            checks["wick_sweep_below_crt_low"] = now_low < lo
            checks["zone_not_previously_swept"] = (
                not config.reject_previous_sweep
                or between.empty
                or bool((between["Low"] >= lo).all())
            )
        else:
            # body 變體：先有完成日K「收盤跌破」，今日 K 收復。
            checks["body_break_below_crt_low"] = bool(
                not between.empty and float(between.iloc[-1].Close) < lo
            )
            checks["zone_not_previously_reclaimed"] = bool(
                between.empty or len(between) == 1
                or (between.iloc[:-1]["Close"] < lo).all()
            )
        if not all(checks.values()):
            fail_reasons.update(k for k, v in checks.items() if not v)
            continue
        v20 = float(x["Volume"].iloc[-21:-1].mean()) if len(x) >= 21 else 0.0
        today_vol = float(estimated_volume if estimated_volume is not None else current.Volume)
        vratio = today_vol / v20 if v20 > 0 else 1.0
        close_pos = (now_close - now_low) / max(float(current.High - current.Low), 1e-10)
        reclaim_dist = max(0.0, (now_close - lo) / lo)
        score = min(10.0, round(3 + close_pos * 3 + min(2, reclaim_dist * 50) + min(2, max(0, vratio - 1)), 2))
        swept_low = min(now_low, float(between["Low"].min()) if not between.empty and config.tbs_mode == "body" else now_low)
        record = {
            **base, **z, "signal": True, "checks": checks, "failure_reasons": [],
            "signal_date": last_date, "confirm_date": last_date,
            "break_date": (between.index[-1].date().isoformat() if config.tbs_mode == "body" and not between.empty else last_date),
            "close": now_close, "sweep_low": swept_low,
            "sweep_depth_ratio": round((lo - min(lo, swept_low)) / width, 5),
            "score": score, "estimated_volume": today_vol,
            "suggested_stop": round(swept_low * (1 - config.stop_buffer_pct), 2),
            "signal_id": _signal_id(strategy, z["formation_date"], last_date),
            "trigger_summary": "長黑CRT區間；當日跌破下緣、收盤收復" if config.tbs_mode == "wick"
            else "長黑CRT區間；先實體收破、再收復",
            "tbs_mode": config.tbs_mode,
        }
        if best is None or (record["score"], z["formation_date"]) > (best["score"], best["formation_date"]):
            best = record
    if best:
        return best
    return {**base, "failure_reasons": sorted(fail_reasons) or ["未找到有效CRT與當日收復訊號"]}


def generate_signal(record: dict[str, Any]) -> dict[str, Any] | None:
    return record if record.get("signal") else None
