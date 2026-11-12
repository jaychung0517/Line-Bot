"""Source-only synthetic regressions: observed K != official market session."""
from datetime import date,timedelta
import pytest
from research_backtest.historic_sixteen_observed_calendar_audit import (
    observation,caldays,compute,STATE,HORIZONS,ENTRY_VOLUME_SHARES,
)


def days(dates,vols):
    return [{"date":d,"stock_id":"6149","volume_shares":v}
            for d,v in zip(dates,vols)]


def test_observed_Tplus1_can_be_115_calendar_days_after_T():
    dates=["2006-12-29","2007-04-23","2007-04-24","2007-04-25",
           "2007-04-26","2007-04-27","2007-04-30","2007-05-01",
           "2007-05-02","2007-05-03","2007-05-04"]
    b=days(dates,[150000,1000]+[2000]*9)
    x=observation(b,0,10)
    assert x["calendar_days_T_to_Tplus1"] == 115
    assert x["largest_observed_bar_gap_days_T_to_TplusH"] == 115
    assert x["calendar_days_T_to_TplusH"] > 115
    assert all(x[f"gap_any_{d}days"] is True for d in (8,14,30))
    assert x["tplus1_volume_le1000"] is True
    assert x["tplus1_volume_le10000"] is True
    assert x["tplus1_volume_lt500000"] is True
    assert x["missing_future_observed_stock_bars"] is False


def test_short_weekend_is_not_8day_source_gap_and_not_verified_session():
    b=days(["2020-01-10","2020-01-13","2020-01-14","2020-01-15",
            "2020-01-16","2020-01-17"],[100000]*6)
    x=observation(b,0,5)
    assert x["calendar_days_T_to_Tplus1"] == 3
    assert x["largest_observed_bar_gap_days_T_to_TplusH"] == 3
    assert x["gap_any_8days"] is False
    assert x["calendar_days_T_to_TplusH"] == 7


def test_observed_calendar_warning_is_not_proof_of_stop():
    b=days(["2020-01-20","2020-01-30","2020-01-31","2020-02-03",
            "2020-02-04","2020-02-05"],[10000]*6)
    x=observation(b,0,5)
    assert x["largest_observed_bar_gap_days_T_to_TplusH"] == 10
    assert x["gap_any_8days"] is True
    assert x["gap_any_14days"] is False
    assert x["tplus1_volume_le10000"] is True
    # Jan 20-Jan30 may include exchange holidays: classification remains warning.


def test_future_censor_is_not_zero_return_or_filled_stock_day():
    b=days(["2008-09-08","2008-09-09","2008-09-10"],[10000]*3)
    x=observation(b,1,3)
    assert x["missing_future_observed_stock_bars"] is True
    assert x["tplus1_date"] is None
    assert x["tplus1_volume_shares"] is None
    assert x["gap_any_8days"] is None


def test_volume_threshold_boundary_and_no_lookahead_into_current_signal():
    b=days(["2008-07-07","2008-07-08","2008-07-09",
            "2008-07-10","2008-07-11","2008-07-14"],[500000,10000,2,2,2,2])
    x=observation(b,0,5)
    assert x["tplus1_volume_le1000"] is False
    assert x["tplus1_volume_le10000"] is True
    assert x["tplus1_volume_le100000"] is True
    assert x["tplus1_volume_lt500000"] is True


def test_nonchronological_bars_and_invalid_volumes_fail_closed():
    b=days(["2007-04-23","2006-12-29","2007-04-24",
            "2007-04-25"],[1000]*4)
    with pytest.raises(ValueError,match="chronology"):
        observation(b,0,3)
    z=days(["2007-04-23","2007-04-24","2007-04-25",
            "2007-04-26"],[1000,float("nan"),1000,1000])
    with pytest.raises(ValueError,match="volume"):
        observation(z,0,3)


def test_6149_original_archive_hashes_are_immutable():
    with pytest.raises(ValueError,match="original immutable source ZIP SHA"):
        compute(b"bad",b"bad",b"bad")
    assert STATE.endswith("EXCHANGE_SESSIONS")
    assert HORIZONS==(1,3,5,10)
    assert ENTRY_VOLUME_SHARES==(1000,10000,100000,500000)
