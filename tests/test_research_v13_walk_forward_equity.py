import pytest

from research_backtest.v13_walk_forward_equity import evaluate


def test_selection_uses_prior_years_and_reports_losing_fold():
    dates = ["2023-12-29", "2024-01-02", "2024-12-31", "2025-01-02"]
    curves = [
        {"id": name, "curve": [
            {"date": day, "marked_account_equity": value}
            for day, value in zip(dates, values)
        ]}
        for name, values in [("A", [110, 80, 90, 300]), ("B", [105, 110, 120, 126])]
    ]
    result = evaluate(curves, 100, 2024)
    first, second = result["folds"]
    assert [first["candidate"], second["candidate"]] == ["A", "B"]
    assert first["test"]["pnl_ntd"] == -20
    assert first["test"]["max_drawdown"] == pytest.approx(30 / 110)
    assert second["test"]["net_return"] == pytest.approx(0.05)
    assert result["positive_test_folds"] == 1
    assert not result["formal_result"]


def test_comparison_rejects_misaligned_calendars():
    curves = [
        {"id": name, "curve": [{"date": day, "marked_account_equity": 100}]}
        for name, day in [("A", "2024-01-02"), ("B", "2024-01-03")]
    ]
    with pytest.raises(ValueError, match="same daily valuation calendar"):
        evaluate(curves, 100, 2024)
