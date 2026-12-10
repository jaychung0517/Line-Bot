from research_us.study3 import GRID3, combos


def test_grid_size():
    c = combos()
    assert len(c) == 7 * 6 * 6 * 3 == 756
    assert all(not p.use_i and p.use_bottom for p in c.values())
    assert GRID3["ema_b"][-1] == 300 and GRID3["dd"][0] == 10.0


def test_r2_joint_grid_size():
    from research_us.study3 import combos_r2
    c = combos_r2()
    assert len(c) == 5 * 4 * 3 * 3 * 4 * 3 == 2160
    assert all(p.use_i and p.use_bottom for p in c.values())
