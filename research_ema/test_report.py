import numpy as np
import pandas as pd
import pytest

from research_ema.report import verdict_index, verdict_stocks


def test_verdict_stocks_halves_split_by_entry_date():
    tr = pd.DataFrame({"version": "v_main", "entry_date": ["2021-12-31", "2021-06-01", "2022-01-03", "2025-01-01"],
                       "net_pct": [3.0, -1.0, -2.0, 1.0]})
    m = pd.DataFrame({"code": ["a", "a"], "version": ["v_main", "bh_main"], "mar": [1.0, 0.5], "eligible": [True, True]})
    v = verdict_stocks(m, tr, "v_main")
    assert v["a_first"] == pytest.approx(1.0) and v["a_second"] == pytest.approx(-0.5) and not v["a_pass"]
    assert v["b_share"] == 1.0 and v["b_pass"] and not v["effective"]


def test_verdict_b_share_eligible_only():
    tr = pd.DataFrame({"version": "v_cons", "entry_date": ["2020-01-01", "2023-01-01"], "net_pct": [1.0, 1.0]})
    m = pd.DataFrame({"code": ["a", "a", "b", "b", "c", "c"],
                      "version": ["v_cons", "bh_cons"] * 3,
                      "mar": [2.0, 1.0, 0.1, 1.0, 0.1, 1.0],
                      "eligible": [True, True, True, True, False, False]})
    v = verdict_stocks(m, tr, "v_cons")
    assert v["n_eligible"] == 2 and v["b_share"] == 0.5 and not v["b_pass"]
    assert v["b_share_all"] == pytest.approx(1 / 3) and not v["effective"]


def test_verdict_index_requires_both():
    tr = pd.DataFrame({"version": "tx_both_base_main", "entry_date": ["2005-01-03", "2015-01-05"], "net_pct": [2.0, 1.0]})
    m = pd.DataFrame({"version": ["tx_both_base_main", "bh_0050_main"], "mar": [0.1, 0.2]})
    v = verdict_index(m, tr, "tx_both_base_main")
    assert v["a_pass"] and not v["b_pass"] and not v["effective"]
    m.loc[0, "mar"] = 0.3
    assert verdict_index(m, tr, "tx_both_base_main")["effective"]


def test_index_section_cash_row_without_cash_curve():
    from research_ema.report import index_section
    dates = pd.bdate_range("2021-01-04", "2023-12-29")
    vers = [f"tx_{m}_base_main" for m in ("both", "long", "short")] + ["e50_long_base_main", "bh_0050_main", "b_filter"]
    years = [f"y{y}" for y in (2021, 2022, 2023)]
    m = pd.DataFrame({"version": vers + ["cash"], "cagr": 0.05, "mdd": -0.1, "mar": 0.5, "final": 1.1, "exposure": 0.5,
                      "worst_year": -0.02, "seg_2020–26": 0.05, **{y: 0.01 for y in years}})
    curves = pd.DataFrame({"date": dates.strftime("%Y-%m-%d"), **{v: np.linspace(1, 1.2, len(dates)) for v in vers}})
    tr = pd.DataFrame({"version": "tx_both_base_main", "leg": "hold", "kind": "first", "side": 1,
                       "entry_date": ["2021-02-01"], "net_pct": [1.0], "bars": [5]})
    lines = "\n".join(index_section(m, tr, curves)[0]).splitlines()
    row = next(x for x in lines if "Cash 1%" in x and x.count("|") == 5)
    assert 0.9 < float(row.split("|")[2]) < 1.1


def test_index_yearly_table_skips_years_column():
    from research_ema.report import index_section
    dates = pd.bdate_range("2021-01-04", "2022-12-30")
    vers = [f"tx_{m}_base_main" for m in ("both", "long", "short")] + ["e50_long_base_main", "bh_0050_main", "b_filter"]
    m = pd.DataFrame({"version": vers + ["cash"], "cagr": 0.05, "mdd": -0.1, "mar": 0.5, "final": 1.1, "exposure": 0.5,
                      "years": 2.0, "worst_year": -0.02, "y2021": 0.01, "y2022": 0.02})
    curves = pd.DataFrame({"date": dates.strftime("%Y-%m-%d"), **{v: np.linspace(1, 1.2, len(dates)) for v in vers}})
    tr = pd.DataFrame({"version": "tx_both_base_main", "leg": "hold", "kind": "first", "side": 1,
                       "entry_date": ["2021-02-01"], "net_pct": [1.0], "bars": [5]})
    lines = "\n".join(index_section(m, tr, curves)[0]).splitlines()
    sec = lines[lines.index("### 3.4 Yearly returns (%)"):]
    sec = sec[:next(i for i, x in enumerate(sec[1:], 1) if x.startswith("###"))]
    first = [x.split("|")[1].strip() for x in sec if x.startswith("| ")]
    assert first == ["year", "2021", "2022"]


def test_effective_line_lists_passing_versions_or_none():
    from research_ema.report import effective_line
    vd = {"tx_long_base_main": {"effective": True}, "tx_both_base_main": {"effective": False},
          "e50_long_step_cons": {"effective": True}}
    assert effective_line(vd) == "TX futures｜long only｜fixed 30% giveback｜main cost; 0050｜long only｜stepped｜conservative cost"
    assert effective_line({"both_base_main": {"effective": False}}) == "none"
