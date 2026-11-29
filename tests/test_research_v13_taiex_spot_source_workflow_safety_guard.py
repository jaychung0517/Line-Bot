"""Static safety contract for owner-private TAIEX source workflow.

This only tests source QA termination, not strategy simulation.
"""
from pathlib import Path


def test_private_source_stops_on_review_and_completion():
    path=Path(__file__).resolve().parents[1]/".github/workflows/tw_volume_v13_finmind_free_taiex_historical_source.yml"
    workflow=path.read_text(encoding="utf-8")
    section=workflow.split("Restore prior original TradingDate and latest own-namespace checkpoint",1)[1]
    assert "GITHUB_EVENT_NAME" in section
    assert "pilot_verified" in section
    assert "review_required | length" in section
    assert "completed | length" in section
    assert "calendar_date_count" in section
    assert "review_count > 0" in section
    assert "completed_count >= expected_count" in section
    assert "eligible=false" in section
    assert "TAIEX_SPOT_FINMIND_FREE_5S_202109_202611_PRIVATE_SOURCE_V1" in section
    assert "source-idle" in workflow
    assert "FINMIND_API_TOKEN" in workflow
    assert "on:" in workflow
    assert "workflow_dispatch:" in workflow


def test_archived_recovery_requires_manual_dispatch_on_main():
    path = Path(__file__).resolve().parents[1] / ".github/workflows/v13_market_daily_recovery.yml"
    header = path.read_text(encoding="utf-8").split("permissions:", 1)[0]
    assert "workflow_dispatch:" in header
    assert "pull_request:" in header
    assert "schedule:" not in header
    assert "push:" not in header


def test_no_market_filter_or_trading_run_added_to_source_workflow():
    path=Path(__file__).resolve().parents[1]/".github/workflows/tw_volume_v13_finmind_free_taiex_historical_source.yml"
    workflow=path.read_text(encoding="utf-8")
    assert "v13_finmind_free_taiex_2021_2026_resumable_collector" in workflow
    assert "v13_taiex_spot_market_ema_gates" not in workflow
    assert "pattern_scanner_stage1_integrated.py" not in workflow
    assert "stock_scanner_integrated.yml" not in workflow
