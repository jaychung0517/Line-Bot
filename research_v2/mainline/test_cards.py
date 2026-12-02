import numpy as np
import pandas as pd

from research_v2.mainline.cards import card_stats
from research_v2.mainline.test_study_a import FACT, synth


def test_card_stats_periods_and_costs():
    ev, _ = synth()
    r = np.random.default_rng(1)
    tr = pd.concat([pd.DataFrame({"ev_id": ev["ev_id"], "cost": c, "exit_id": "H20", "status": "OK",
                                  "net_pct": r.normal(1 if c == "main" else 0.5, 3, len(ev))}) for c in ("main", "cons")])
    out = card_stats(ev, tr, "ratio_bucket=5+", "H20", factors=FACT, patterns=["low_base"])
    assert set(out["period"]) == {"train", "validate", "holdout", "all"} and set(out["cost"]) == {"main", "cons"}
    a = out[(out.period == "all") & (out.cost == "main")].iloc[0]
    assert a["n"] == int((ev["ratio_bucket"] == "5+").sum())
    assert out[(out.period == "all") & (out.cost == "cons")].iloc[0]["mean"] < a["mean"]
