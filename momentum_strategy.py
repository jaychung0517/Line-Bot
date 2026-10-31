"""短線量價突破 Momentum；只取截至訊號日的資料，不以資金上限篩股票。"""
from __future__ import annotations
from dataclasses import dataclass
import hashlib
from typing import Any

import pandas as pd
from crt_tbs import normalize_ohlcv


@dataclass(frozen=True)
class MomentumConfig:
    min_price: float = 20.0
    max_price: float = 150.0
    min_value_20d: float = 80_000_000.0  # 股 * 元
    min_day_gain: float = 0.02
    max_day_gain: float = 0.07
    min_volume_ratio: float = 1.8
    max_volume_ratio: float = 4.0
    min_close_location: float = 0.75
    max_gain_5d: float = 0.15
    max_gain_20d: float = 0.35
    max_above_ma5: float = 0.08
    stop_buffer_pct: float = 0.002


DEFAULT = MomentumConfig()


def detect_momentum(
    df: pd.DataFrame,
    institutional: dict[str, Any] | None = None,
    config: MomentumConfig = DEFAULT,
    confirm_time: str = "close",
    estimated_volume: float | None = None,
) -> dict[str, Any]:
    x = normalize_ohlcv(df)
    res = {
        "signal": False, "strategy": "momentum", "checks": {}, "failure_reasons": [],
        "status": "provisional" if confirm_time == "intraday" else "confirmed",
    }
    if len(x) < 41:
        return {**res, "failure_reasons": ["至少需41根日K"]}
    today = x.iloc[-1]; prev = x.iloc[-2]; close = float(today.Close)
    ma5 = float(x.Close.iloc[-5:].mean())
    ma10 = float(x.Close.iloc[-10:].mean())
    ma20 = float(x.Close.iloc[-20:].mean())
    v20 = float(x.Volume.iloc[-21:-1].mean())
    today_vol = float(estimated_volume if estimated_volume is not None else today.Volume)
    vol_ratio = today_vol / v20 if v20 > 0 else 0
    value20 = float((x.Close * x.Volume).iloc[-21:-1].mean())
    gain = close / float(prev.Close) - 1
    r5 = close / float(x.Close.iloc[-6]) - 1
    r20 = close / float(x.Close.iloc[-21]) - 1
    day_loc = (close - float(today.Low)) / max(float(today.High - today.Low), 1e-9)
    checks = {
        "price_band": config.min_price <= close <= config.max_price,
        "value20": value20 >= config.min_value_20d,
        "moving_averages": close > ma5 > ma10 and close > ma20,
        "breakout_10d": close > float(x.High.iloc[-11:-1].max()),
        "gain_2_to_7pct": config.min_day_gain <= gain <= config.max_day_gain,
        "volume_ratio": config.min_volume_ratio <= vol_ratio <= config.max_volume_ratio,
        "strong_close": day_loc >= config.min_close_location,
        "gain_5d": r5 <= config.max_gain_5d,
        "gain_20d": r20 <= config.max_gain_20d,
        "not_overextended": close / ma5 - 1 <= config.max_above_ma5,
    }
    res["checks"] = checks
    res["failure_reasons"] = [k for k, ok in checks.items() if not ok]
    if not all(checks.values()):
        return res
    # 機構買超資料只加分，不在盤中當必要條件。
    bonus = 0.0
    if institutional:
        bonus += 0.5 if institutional.get("investment_trust_buy_2d") else 0
        bonus += 0.5 if institutional.get("foreign_and_trust_buy_today") else 0
        bonus += min(0.5, max(0, float(institutional.get("relative_strength_5d_vs_taiex", 0))) * 10)
    score = min(10.0, round(5 + day_loc * 2 + min(1.5, (vol_ratio - 1) / 2) + bonus, 2))
    date = x.index[-1].date().isoformat()
    return {
        **res, "signal": True, "failure_reasons": [], "signal_date": date,
        "close": close, "day_gain": gain, "volume_ratio": round(vol_ratio, 3),
        "average_value_20d": value20, "score": score,
        "suggested_stop": round(float(today.Low) * (1 - config.stop_buffer_pct), 2),
        "signal_id": hashlib.sha256(f"momentum:{date}".encode()).hexdigest()[:20],
        "trigger_summary": "10日新高＋均線多頭＋量增強勢收盤",
    }
