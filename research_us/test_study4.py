from research_us.study4 import variants


def test_variants_grids():
    v = variants()
    assert set(v) == {"現金版", "B閘門版", "不看B版"}
    assert len(v["現金版"]) == len(v["B閘門版"]) == 7 * 6 * 6 * 4
    assert len(v["不看B版"]) == 6 * 4
    assert all(p.b_out_expo == 0 for p in v["現金版"].values())
    assert all(p.b_out_expo == 1 and p.use_b for p in v["B閘門版"].values())
    assert all(not p.use_b and not p.use_i for p in v["不看B版"].values())
    assert {p.bottom_lever for p in v["不看B版"].values()} == {1.5, 2.0, 2.5, 3.0}
