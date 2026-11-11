"""Static safety check for two distinct GitHub run completion triggers."""
from pathlib import Path


def test_source_workflow_autoseals_only_on_own_main_push_or_manual_seal():
    root = Path(__file__).resolve().parents[1] / ".github" / "workflows"
    source = (root / "tw_volume_synthetic_checkpoint.yml").read_text(encoding="utf-8")
    assert "  push:" in source and "branches: [main]" in source
    assert "'.github/workflows/tw_volume_synthetic_checkpoint.yml'" in source
    assert "github.event_name == 'push' || inputs.mode == 'seal'" in source
    assert "name: tw-synthetic-checkpoint-digest" in source
    assert "checkpoint-work/checkpoint.sha256" in source
    assert "retention-days: 14" in source
    assert "upload_to_drive" not in source


def test_auto_restore_has_strict_trigger_scope_and_no_secrets():
    root = Path(__file__).resolve().parents[1] / ".github" / "workflows"
    restore = (root / "tw_volume_synthetic_checkpoint_restore_auto.yml").read_text(encoding="utf-8")
    assert "  workflow_run:" in restore and "types: [completed]" in restore
    assert "TW Volume Synthetic Checkpoint Cross-Run (isolated)" in restore
    assert "github.event.workflow_run.conclusion == 'success'" in restore
    assert "github.event.workflow_run.event == 'push'" in restore
    assert "github.event.workflow_run.head_branch == 'main'" in restore
    assert "github.event.workflow_run.repository.full_name == github.repository" in restore
    assert "ref: ${{ github.event.workflow_run.head_sha }}" in restore
    assert "github.event.workflow_run.id" in restore
    assert "name: tw-synthetic-checkpoint" in restore
    assert "name: tw-synthetic-checkpoint-digest" in restore
    assert "python -m research_backtest.cross_run_checkpoint validate" in restore
    assert "python -m research_backtest.checkpoint_restore" in restore
    assert "python -m research_backtest.checkpoint_integrity verify" in restore
    assert "durable_backup_verified=False" in restore
    assert "actions: read" in restore and "contents: read" in restore
    assert "permissions: write" not in restore
    assert "secrets." not in restore
    assert "schedule:" not in restore
    assert "pull_request:" not in restore
