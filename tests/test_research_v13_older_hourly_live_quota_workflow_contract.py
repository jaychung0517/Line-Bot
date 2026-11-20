"""No-network CI contract: earlier-year pilot yields before making provider GETs.

The market/stock DATA source main scheduler is unchanged by this pilot.
"""
from pathlib import Path


def test_private_older_years_workflow_hourly_and_fails_closed_before_api():
    text = Path(".github/workflows/tw_volume_v13_finmind_2017_2019_pilot.yml").read_text(
        encoding="utf-8")
    assert "cron: '43 * * * *'" in text
    assert "group: tw-volume-v13-finmind-free-2017-19-pilot-one-writer" in text
    assert 'id: quota' in text
    assert 'from research_backtest.v13_finmind_free_taiex_2021_2026_resumable_collector import get_quota_usage' in text
    assert 'q["api_request_limit"]-q["user_count"]>=80' in text
    assert "--max-calls 7" in text
    assert "--max-calls 3" in text
    assert "TW_VOLUME_GDRIVE_FOLDER_ID" in text
    assert "v13_drive_backup_preflight" in text
    quota_at = text.index("Live FinMind shared token quota guard before ANY old-source GET")
    first_stock = text.index("At most 7 NEW bounded 2017-2019 stock requests per run")
    first_index = text.index("At most 3 independent earlier-price-index candidate source days")
    assert quota_at < first_stock < first_index
    # Both source calls must be guarded by the same live token-wide headroom.
    assert "if: steps.idle.outputs.permit == 'true' && steps.quota.outputs.permit == 'true'" in text.split(
        "At most 7 NEW bounded 2017-2019 stock requests per run", 1)[1].split("run: |", 1)[0]
    assert "if: steps.idle.outputs.permit == 'true' && steps.quota.outputs.permit == 'true'" in text.split(
        "At most 3 independent earlier-price-index candidate source days", 1)[1].split("run: |", 1)[0]


def test_main_daily_workflow_schedule_is_not_changed_by_historic_pilot():
    text = Path(".github/workflows/tw_volume_v13_finmind_balanced_daily_sync.yml").read_text(
        encoding="utf-8")
    assert "cron: '7 11,13,15,17,19 * * 1-6'" in text
    assert "concurrency:" in text
    assert "tw-volume-v13-finmind-free-single-stock-index-incremental-writer" in text
