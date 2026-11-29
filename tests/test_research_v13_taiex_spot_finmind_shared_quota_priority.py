"""Protect research-only FinMind Free shared-token priority switch."""
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def test_completed_2020_2022_stock_archive_auto_source_temporarily_paused():
    path=ROOT/".github/workflows/tw_volume_v13_finmind_free_historical_idle.yml"
    header=path.read_text(encoding="utf-8").split("permissions:",1)[0]
    assert "workflow_dispatch:" in header
    assert "schedule:" not in header
    assert "push:" not in header
    assert "2020-2022" in header
    assert "2176/2176" in header

def test_price_index_source_uses_shared_quota_budget_below_registered_600():
    collector=(ROOT/"research_backtest/v13_finmind_free_taiex_2021_2026_resumable_collector.py").read_text(encoding="utf-8")
    workflow=(ROOT/".github/workflows/tw_volume_v13_finmind_free_taiex_historical_source.yml").read_text(encoding="utf-8")
    assert "MAX_CALLS=540" in collector
    assert "QUOTA_SAFETY_BUFFER=60" in collector
    assert "QUOTA_RECHECK_EVERY=20" in collector
    assert "api.web.finmindtrade.com/v2/user_info" in collector
    assert "used+next_block>limit-QUOTA_SAFETY_BUFFER" in collector
    assert "calls=540" in workflow
    assert "calls=175" not in workflow
    header = workflow.split("permissions:", 1)[0]
    assert "workflow_dispatch:" in header
    assert "schedule:" not in header
    assert "push:" not in header
    assert "v13_taiex_spot_market_ema_gates" not in workflow

def test_source_only_modes_preserve_current_stock_and_market_replay_rules():
    workflow=(ROOT/".github/workflows/tw_volume_v13_finmind_free_taiex_historical_source.yml").read_text(encoding="utf-8")
    assert "pattern_scanner_stage1_integrated.py" not in workflow
    assert "stock_scanner_integrated.yml" not in workflow
    assert "kronos" not in workflow.lower()
