"""Offline V1.3 fixed-principal 11-mode streaming replay (research only).

Reads a PRIVATE, separately SHA-pinned event+bar JSONL prepared from original
source archives. Writes no provider data to GitHub and makes no network calls.
Each row is ONE code/T signal with its as-of-T completed bars, future bars,
pre-entry Entry specification and original source SHA. Every variant uses
exactly the SAME pre-entry information, fixed principal and R0. A missing
historical tick explicitly blocks the two new E3 variants; it cannot become
an invented rounded protective stop.

This is modeled OHLC execution, NOT exchange-confirmed fills, issuer PIT,
corporate-action/odd-lot acceptance, 100%-cash portfolio execution or formal
market-EMA acceptance. Existing older derived CSVs lacking exit fills are
NOT a sufficient input to this replay.
"""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re
import tempfile

from research_backtest.v13_actual_money_return_accounting import (
    ALL_EXIT_IDS, TaiwanCostAssumption,
)
from research_backtest.v13_structural_dynamic_r_engine import Entry
from research_backtest.v13_wave_target_then_ema import (
    Bar, replay_fixed_principal, validate_bar,
)

CODE = re.compile(r"^[0-9]{4}$")
SHA = re.compile(r"^[0-9a-f]{64}$")
E3_WITH_BREAKEVEN = frozenset(("E3_EMA5", "E3_EMA10"))
STATUS_STUDY = "EXPLORATORY_ONLY_MODEL_FILLS_NO_HISTORIC_RIGHTS_PIT_OR_MARKET_ACCEPTANCE"


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for b in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(b)
    return h.hexdigest()


def _date(s: str) -> str:
    if not isinstance(s, str) or date.fromisoformat(s).isoformat() != s:
        raise ValueError("Invalid ISO session date")
    return s


def read_event(raw: dict) -> tuple[str, str, str, Entry, list[Bar], list[Bar], float | None]:
    if not isinstance(raw, dict):
        raise ValueError("Event must be a JSON object")
    code, tday, sha = raw["code"], raw["signal_date"], raw["original_source_sha256"]
    if not isinstance(code, str) or CODE.fullmatch(code) is None:
        raise ValueError("Invalid code")
    _date(tday)
    if not isinstance(sha, str) or SHA.fullmatch(sha) is None:
        raise ValueError("Missing original archive response SHA")
    spec = Entry(**raw["entry_spec"])
    asof = [Bar(**x) for x in raw["asof_bars"]]
    future = [Bar(**x) for x in raw["future_bars"]]
    if len(asof) < 5 or asof[-1].date != tday:
        raise ValueError("T completed bars and exact signal day required")
    if any(_date(x.date) != x.date for x in asof + future):
        raise ValueError("Invalid session date")
    if any(a.date >= b.date for a, b in zip(asof, asof[1:])):
        raise ValueError("As-of-T bars not strictly chronological")
    if any(a.date >= b.date for a, b in zip(future, future[1:])):
        raise ValueError("Future bars not strictly chronological")
    if future and future[0].date <= tday:
        raise ValueError("Future data leaked into signal period")
    for b in asof + future:
        if not (b.unverified_corporate_action or b.halted_or_untradable):
            validate_bar(b)
    if abs(asof[-1].close - spec.signal_close) > 1e-6:
        raise ValueError("Signal T close disagrees with as-of-T bar")
    if abs(asof[-1].high - spec.signal_high) > 1e-6:
        raise ValueError("Signal T high disagrees with as-of-T bar")
    tick = raw.get("historical_tick_size")
    if tick is not None:
        tick = float(tick)
        if not 0 < tick < 1000:
            raise ValueError("Invalid tick input")
    return code, tday, sha, spec, asof, future, tick


def replay_one(event: dict, *, principal_ntd: float,
               costs: TaiwanCostAssumption) -> tuple[list[dict], list[dict]]:
    code, tday, rawsha, spec, asof, future, tick = read_event(event)
    scenarios, fills = [], []
    for mode in ALL_EXIT_IDS:
        if mode in E3_WITH_BREAKEVEN and tick is None:
            outcome = {
                "status": "UNVERIFIED_HISTORICAL_TICK",
                "reason": "E3_FEE_INCLUSIVE_STOP_REQUIRES_TICK",
                "net_R": None, "net_profit_ntd": None,
                "net_return_pct": None, "trades": [],
            }
        else:
            outcome = replay_fixed_principal(
                spec, asof, future, mode=mode,
                principal_ntd=principal_ntd, costs=costs, tick_size=tick,
            )
        status = outcome["status"]
        complete = status == "SIMULATED_EXIT" and outcome.get("remaining_shares") == 0
        if complete != (outcome.get("net_profit_ntd") is not None):
            raise ValueError("Completed-only realized money gate failed")
        if not complete and (outcome.get("net_R") is not None
                             or outcome.get("net_return_pct") is not None):
            raise ValueError("Censored/nonentry trade has a forbidden return")
        allocation = outcome.get("allocation") or {}
        shares = allocation.get("shares", 0)
        trades = outcome.get("trades") or []
        if shares:
            sold = sum(int(x["shares"]) for x in trades)
            if sold > shares or (complete and sold != shares):
                raise ValueError("Sell shares exceed original buy or incomplete exit")
            fills.append({
                "code": code, "signal_date": tday, "mode": mode,
                "date": outcome["entry_date"], "side": "BUY_ASSUMED_OPEN",
                "price": outcome["entry"], "shares": shares,
                "commission_ntd": round(allocation["buy_cash_ntd"] - shares * outcome["entry"], 9),
                "tax_ntd": 0, "reason": "TPLUS1_MODELED_NOT_EXCHANGE_VERIFIED",
                "source_sha256": rawsha,
            })
            for trade in trades:
                fills.append({
                    "code": code, "signal_date": tday, "mode": mode,
                    "date": trade["date"], "side": "SELL_ASSUMED_OHLC",
                    "price": trade["price"], "shares": trade["shares"],
                    "commission_ntd": trade["sell_commission_ntd"],
                    "tax_ntd": trade["sell_tax_ntd"],
                    "reason": trade["reason"], "source_sha256": rawsha,
                })
        scenarios.append({
            "code": code, "signal_date": tday, "mode": mode,
            "source_sha256": rawsha, "status": status,
            "reason": outcome.get("reason"),
            "entry_date": outcome.get("entry_date"),
            "entry_price": outcome.get("entry"),
            "initial_stop": outcome.get("initial_stop"),
            "exit_date": outcome.get("exit_date"),
            "remaining_shares": outcome.get("remaining_shares"),
            "buy_shares": shares, "buy_cash_ntd": allocation.get("buy_cash_ntd"),
            "unused_principal_ntd": allocation.get("unused_principal_ntd"),
            "sell_orders": len(trades),
            "net_R": outcome.get("net_R") if complete else None,
            "net_return_pct": outcome.get("net_return_pct") if complete else None,
            "net_profit_ntd": outcome.get("net_profit_ntd") if complete else None,
            "study_status": STATUS_STUDY,
            "historical_tick_supplied_not_venue_verified": tick is not None,
        })
    if len(scenarios) != len(ALL_EXIT_IDS):
        raise AssertionError("11 modes lost")
    return scenarios, fills


def run(source: Path, out: Path, *, expected_sha256: str,
        expected_events: int, principal_ntd: float,
        costs: TaiwanCostAssumption | None = None) -> dict:
    if not SHA.fullmatch(expected_sha256):
        raise ValueError("Explicit original input SHA required")
    if not isinstance(expected_events, int) or expected_events <= 0:
        raise ValueError("Positive frozen event count required")
    if out.exists() or not source.is_file():
        raise ValueError("Refusing overwrite or missing source")
    actual_sha = digest(source)
    if actual_sha != expected_sha256:
        raise ValueError("Input original SHA mismatch")
    costs = costs or TaiwanCostAssumption()
    costs.validate()
    if not 0 < principal_ntd <= 10**12:
        raise ValueError("Invalid scenario principal")
    seen = set()
    statuses = {m: Counter() for m in ALL_EXIT_IDS}
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".v13_fixed_capital_", dir=out.parent) as tmp:
        work = Path(tmp)
        scenarios_path, fills_path = work/"scenarios.jsonl", work/"modeled_order_fills.jsonl"
        event_count = total_fills = 0
        with source.open("r", encoding="utf-8") as src, \
             scenarios_path.open("w", encoding="utf-8") as s, \
             fills_path.open("w", encoding="utf-8") as f:
            for line in src:
                if not line.strip():
                    raise ValueError("Blank input line")
                event = json.loads(line)
                key = (event["code"], event["signal_date"])
                if key in seen:
                    raise ValueError("Duplicate code/T signal")
                seen.add(key)
                rows, ledger = replay_one(event, principal_ntd=principal_ntd, costs=costs)
                for row in rows:
                    statuses[row["mode"]][row["status"]] += 1
                    s.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
                for fill in ledger:
                    f.write(json.dumps(fill, ensure_ascii=False, sort_keys=True) + "\n")
                event_count += 1
                total_fills += len(ledger)
        if event_count != expected_events or len(seen) != expected_events:
            raise ValueError("Frozen event count mismatch")
        if digest(source) != actual_sha:
            raise ValueError("Source changed during replay")
        if any(sum(v.values()) != expected_events for v in statuses.values()):
            raise AssertionError("A mode omitted some events")
        qa = {
            "study_status": STATUS_STUDY,
            "source_sha256": actual_sha, "source_event_count": event_count,
            "mode_count": len(ALL_EXIT_IDS),
            "scenario_count": event_count * len(ALL_EXIT_IDS),
            "modeled_order_count": total_fills,
            "principal_per_scenario_ntd": principal_ntd,
            "cost_assumptions": asdict(costs),
            "outcomes_per_mode": {k: dict(v) for k, v in statuses.items()},
            "model_fills_not_real_exchange_executions": True,
            "source_issuer_pit_rights_corporate_action_not_accepted": True,
            "official_TAIEX_M0_M3_source_not_accepted": True,
            "portfolio_chronological_cash_management_not_yet_simulated": True,
            "old_net_R_only_derived_csv_cannot_recreate_exit_fills": True,
            "derived_file_sha256": {
                "scenarios.jsonl": digest(scenarios_path),
                "modeled_order_fills.jsonl": digest(fills_path),
            },
        }
        (work/"qa.json").write_text(json.dumps(qa, ensure_ascii=False, indent=2),
                                     encoding="utf-8")
        work.rename(out)
    return qa


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--source", required=True, type=Path)
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--expected-sha256", required=True)
    p.add_argument("--expected-events", required=True, type=int)
    p.add_argument("--principal-ntd", required=True, type=float)
    args = p.parse_args()
    qa = run(args.source, args.out,
             expected_sha256=args.expected_sha256,
             expected_events=args.expected_events,
             principal_ntd=args.principal_ntd)
    print(json.dumps({"events": qa["source_event_count"],
                      "modes": qa["mode_count"],
                      "status": qa["study_status"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
