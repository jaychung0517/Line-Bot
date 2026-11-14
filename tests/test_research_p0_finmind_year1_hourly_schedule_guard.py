"""FinMind Free candidate source downloads completed: no cron/Issue/API repeat.

Synthetic/source-only safeguards. Does not read tokens or call provider.
"""
from pathlib import Path

WF = (Path(__file__).resolve().parents[1] /
      ".github/workflows/tw_volume_p0_finmind_free_year1_hourly.yml")


def test_after_complete_first_phase_manual_recovery_only():
    s = WF.read_text(encoding="utf8")
    assert "on:\n  workflow_dispatch:" in s
    # After full candidate source responses, scheduled and Issue-comment
    # fallback events must not download old source records repeatedly.
    assert "\n  schedule:" not in s
    assert "\n  issue_comment:" not in s
    assert "\n  push:" not in s
    assert "if: github.event_name == 'workflow_dispatch'" in s
    assert "contains(github.event.comment.body" not in s


def test_collector_retains_exact_cumulative_resume_and_quota_controls():
    s = WF.read_text(encoding="utf8")
    assert "cancel-in-progress: false" in s
    assert "tw-volume-finmind-free-year1-one-hourly-run-only" in s
    assert "FINMIND_API_TOKEN: ${{ secrets.FINMIND_API_TOKEN }}" in s
    assert "--previous-state-zip previous_free_state.zip" in s
    assert "p0_finmind_free_year1_hourly_collector" in s


def test_original_source_and_qa_private_drive_backup_retained():
    s = WF.read_text(encoding="utf8")
    for d in ("batch","state","qa"):
        assert "--source-dir private_finmind_year1_hourly/"+d in s
    assert "finmind-free-year1-coverage-$GITHUB_RUN_ID.zip" in s
