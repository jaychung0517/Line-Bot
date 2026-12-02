import numpy as np
import pandas as pd

from research_index.study2 import frontier, walk_forward_chain


def test_frontier_keeps_only_undominated():
    df = pd.DataFrame({"name": list("abcd"), "cagr": [10, 12, 9, 14], "max_dd": [-30, -40, -20, -60]})
    f = frontier(df)
    assert f["name"].tolist() == ["c", "a", "b", "d"]
    df2 = pd.concat([df, pd.DataFrame({"name": ["e"], "cagr": [8], "max_dd": [-35]})])
    assert "e" not in frontier(df2)["name"].tolist()          # 回落比 a 大、報酬比 a 低


def test_walk_forward_chain_uses_only_past():
    d = pd.bdate_range("2000-01-03", "2009-12-31").strftime("%Y-%m-%d")
    n = len(d)
    good_early = np.where(d < "2005-01-01", 0.001, -0.001)     # 前期好、後期差
    good_late = np.where(d < "2005-01-01", -0.0005, 0.002)
    curves = {k: pd.DataFrame({"date": d, "equity": np.cumprod(1 + r)}) for k, r in
              (("early", good_early), ("late", good_late))}
    wf, chain = walk_forward_chain(curves, first_year=2005, min_years=5)
    assert wf.iloc[0]["選中"] == "early"                       # 2005 年只看得到 2000–2004
    assert len(chain) == int((d >= "2005").sum())
