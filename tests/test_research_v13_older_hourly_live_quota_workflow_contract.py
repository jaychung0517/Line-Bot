"""No-network checks for research source scheduling and shared quota guards."""
from pathlib import Path


def test_private_older_years_workflow_hourly_and_fails_closed_before_api():
    text = Path(".github/workflows/tw_volume_v13_finmind_2017_2019_pilot.yml").read_text(
        encoding="utf-8")
    assert "cron: '53 * * * *'" in text
    assert "group: tw-volume-v13-finmind-free-2017-19-pilot-one-writer" in text
    assert 'id: quota' in text
    assert 'from research_backtest.v13_finmind_free_taiex_2021_2026_resumable_collector import get_quota_usage' in text
    assert 'min(600, q["api_request_limit"])-q["user_count"]>50' in text
    assert '--max-calls "${{ steps.pending.outputs.stock_calls }}"' in text
    assert '--max-calls "${{ steps.pending.outputs.index_calls }}"' in text
    assert "TW_VOLUME_GDRIVE_FOLDER_ID" in text
    assert "v13_drive_backup_preflight" in text
    assert "other repo Actions active, zero provider GETs" in text
    assert "protected upcoming daily FinMind sync" not in text
    assert "Choose source-only stock window" in text
    assert "prove_2017_19_complete(p)" in text
    assert "--predecessor-state-zip previous_2017_19.zip" in text
    assert "tw-v13-finmind-free-2016-stock-cumulative-state" in text
    assert "tw-v13-finmind-free-2016-stock-originals-" in text
    pending_at = text.index("Decide remaining historical source work")
    quota_at = text.index("Live FinMind shared token quota guard before ANY old-source GET")
    first_stock = text.index("Collect bounded 2017-2019 stock source requests")
    first_index = text.index("Collect bounded earlier-price-index candidate source days")
    assert pending_at < quota_at < first_stock < first_index
    assert "steps.pending.outputs.stock == 'true' || steps.pending.outputs.index == 'true'" in text[pending_at:quota_at]
    assert "steps.stockstage.outputs.stage == '2017-19'" in text
    assert "steps.stockstage.outputs.stage == '2016'" in text
    assert "steps.pending.outputs.stock == 'true'" in text[first_stock:first_index]
    assert "steps.pending.outputs.index == 'true'" in text[first_index:]
    # Both source calls must be guarded by the same live token-wide headroom.
    assert "if: steps.idle.outputs.permit == 'true' && steps.quota.outputs.permit == 'true'" in text.split(
        "Collect bounded 2017-2019 stock source requests", 1)[1].split("run: |", 1)[0]
    assert "if: steps.idle.outputs.permit == 'true' && steps.quota.outputs.permit == 'true'" in text.split(
        "Collect bounded earlier-price-index candidate source days", 1)[1].split("run: |", 1)[0]


def test_daily_workflow_pauses_automatic_runs_for_baseline_cutoff():
    text = Path(".github/workflows/tw_volume_v13_finmind_balanced_daily_sync.yml").read_text(
        encoding="utf-8")
    assert "on:\n  workflow_dispatch:\n" in text
    assert "  schedule:" not in text
    assert "  push:" not in text
    assert "--through-date 2026-11-15" in text
    assert "concurrency:" in text
    assert "v13-finmind-free-single-stock-index-incremental-writer" in text
