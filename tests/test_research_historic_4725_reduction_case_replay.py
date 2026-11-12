"""Synthetic-only invariants for one dated issuer capital reduction, no API calls."""
import math
import pytest
from research_backtest.historic_4725_reduction_case_replay import (
    STOCK, NEW_FIRST_DAY, SHARE_RETENTION, ratio_adjusted_gross,
    PRICE_SOURCE_ZIP_SHA256, ORIGINAL_MATCHED_ZIP_SHA, COHORT_ARCHIVE_SHA,
    compute,
)


def test_stock_split_share_conversion_not_naive_price_ratio():
    before, after = 6.62, 16.10
    unadj = after / before - 1
    economic, crossed = ratio_adjusted_gross(
        before, after, entry_day="2020-07-08",
        exit_day="2020-07-20", code="4725")
    assert crossed is True
    assert unadj > 1.4
    assert .09 < economic < .11
    assert math.isclose(economic, (after * .4521275 / before - 1),
                        rel_tol=0, abs_tol=1e-12)


def test_tplus5_4725_signal_not_free_151percent_gain():
    economic, crossed = ratio_adjusted_gross(
        7.05, 17.70, entry_day="2020-07-06",
        exit_day="2020-07-21", code=STOCK)
    assert crossed
    assert math.isclose(economic, 17.7 * SHARE_RETENTION / 7.05 - 1,
                        rel_tol=0, abs_tol=1e-12)
    assert .13 < economic < .14
    assert 17.7 / 7.05 - 1 > 1.50


@pytest.mark.parametrize("code,start,end,cross", [
    ("4725", "2020-07-08", "2020-07-20", True),
    ("4725", "2020-07-08", "2020-07-08", False),
    ("4725", "2020-07-20", "2020-07-20", False),
    ("4725", "2020-07-20", "2020-07-21", False),
    ("4725", "2020-07-21", "2020-08-03", False),
    ("4725", "2020-07-07", "2020-07-08", False),
    ("2330", "2020-07-08", "2020-07-20", False),
])
def test_date_only_code_only_no_outcome_selected_filter(code,start,end,cross):
    x, flag=ratio_adjusted_gross(5., 7., entry_day=start, exit_day=end,code=code)
    assert flag is cross
    assert math.isclose(x, 7*(SHARE_RETENTION if cross else 1)/5-1)


def test_invalid_or_backward_source_prices_are_rejected():
    with pytest.raises(ValueError):
        ratio_adjusted_gross(0, 16.1, entry_day="2020-07-08",
                             exit_day=NEW_FIRST_DAY, code=STOCK)
    with pytest.raises(ValueError):
        ratio_adjusted_gross(float("nan"), 16.1, entry_day="2020-07-08",
                             exit_day=NEW_FIRST_DAY, code=STOCK)
    with pytest.raises(ValueError):
        ratio_adjusted_gross(6.62, 16.1, entry_day="2020-08-03",
                             exit_day=NEW_FIRST_DAY, code=STOCK)


def test_exact_source_archive_hash_pins_are_different():
    assert len({PRICE_SOURCE_ZIP_SHA256, ORIGINAL_MATCHED_ZIP_SHA,
                COHORT_ARCHIVE_SHA}) == 3
    assert all(len(x) == 64 for x in (
        PRICE_SOURCE_ZIP_SHA256, ORIGINAL_MATCHED_ZIP_SHA,
        COHORT_ARCHIVE_SHA))


def test_no_fake_source_archive_allowed():
    with pytest.raises(ValueError, match="Original provider price ZIP SHA256"):
        compute(b"not original zip", b"not source", b"not source")
