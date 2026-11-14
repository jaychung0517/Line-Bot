"""Offline guard tests: no market HTTP and no secrets accessed."""
from pathlib import Path

WF = (Path(__file__).resolve().parents[1] /
      ".github/workflows/tw_volume_p0_finmind_free_year1_hourly.yml")


def test_owner_exact_issue_trigger_only():
    s=WF.read_text(encoding="utf8")
    assert "issue_comment:\n    types: [created]" in s
    assert "github.event_name != 'issue_comment'" in s
    assert "github.event.issue.number == 9" in s
    assert "github.event.comment.user.login == 'jaychung0517'" in s
    assert "github.event.comment.body == '/finmind-year1-next'" in s
    assert "contains(github.event.comment.body" not in s


def test_source_collector_quota_and_resume_still_active():
    s=WF.read_text(encoding="utf8")
    assert "cron: '17 * * * *'" in s
    assert "cancel-in-progress: false" in s
    assert "tw-volume-finmind-free-year1-one-hourly-run-only" in s
    assert "FINMIND_API_TOKEN: ${{ secrets.FINMIND_API_TOKEN }}" in s
    assert "--previous-state-zip previous_free_state.zip" in s


def test_all_private_source_artifacts_backed_up():
    s=WF.read_text(encoding="utf8")
    for d in ("batch","state","qa"):
        assert "--source-dir private_finmind_year1_hourly/"+d in s
    assert "finmind-free-year1-coverage-$GITHUB_RUN_ID.zip" in s
