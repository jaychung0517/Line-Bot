"""Prevent regression: independent licensed OGD workflow must install pandas.

Research-only static contract; this test does not call markets or touch production.
"""
from pathlib import Path


def test_p0_licensed_ogd_snapshot_installs_pandas_for_full_research_suite():
    workflow = (
        Path(__file__).resolve().parents[1]
        / ".github/workflows/tw_volume_p0_licensed_ogd_daily_snapshot.yml"
    ).read_text(encoding="utf-8")
    assert "name: TW Volume P0 Licensed OGD TWSE TPEx Full-Market Latest-Day Snapshot (private)" in workflow
    assert "python -m pip install pytest 'pandas>=2,<3'" in workflow
    assert "python -m pytest -q tests/test_research_*.py" in workflow
    assert "cron: '30 3 * * 2-6'" in workflow
    assert "research_backtest.p0_ogd_licensed_daily_market_snapshot" in workflow
    assert "research_backtest.p0_ogd_daily_source_partitions" in workflow
