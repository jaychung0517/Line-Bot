"""Check independent daily source Actions summary reports REAL counters only."""
from pathlib import Path

PATH=Path(__file__).resolve().parents[1] / ".github/workflows/tw_volume_v13_finmind_balanced_daily_sync.yml"


def test_source_progress_summary_has_two_tracks_and_no_false_formal_gate():
    w=PATH.read_text(encoding="utf-8")
    assert "Publish actual source request and same-session stock/spot progress" in w
    assert "GITHUB_STEP_SUMMARY" in w
    assert "private_balanced_source/qa/progress.json" in w
    assert "stock_code_source_replies" in w
    assert "target_code_count" in w
    assert "spot_1330_candidate_days" in w
    assert "candidate_weekdays_after_baseline" in w
    assert "market_sessions_ahead_of_stock" in w
    assert "quota_checks" in w
    assert "new_source_requests" in w
    assert "本批未產生可驗證來源 QA" in w
    assert "來源回應可為空" in w
    assert "不是全部 TWSE 官方收盤驗收" in w


def test_progress_summary_preserves_workflow_safety():
    w=PATH.read_text(encoding="utf-8")
    assert "if: always()" in w
    assert "cron: '7 11,13,15,17,19 * * 1-6'" in w
    assert "One serial 550-request max shared-token slot" in w
    assert "independent-source-replay:" in w
    assert "pattern_scanner_stage1_integrated.py" not in w
    assert "stock_scanner_integrated.yml" not in w
