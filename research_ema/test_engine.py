import numpy as np
import pandas as pd
import pytest

from research_ema.engine import confirmations, flips, special_ema


def test_special_ema_equals_standard_2n_minus_1():
    x = np.array([100, 102, 101, 105, 103, 108, 107, 110, 109, 112.0])
    assert np.allclose(special_ema(x, 67), pd.Series(x).ewm(span=133, adjust=False).mean())
    assert special_ema(x, 67)[1] == pytest.approx(100.029851, abs=1e-6)


def test_confirmations_single_3pct_and_two_bar_1pct():
    e = np.full(4, 100.0)
    bull, bear = confirmations(np.array([103.0, 101.5, 101.0, 100.5]), e)
    assert bull.tolist() == [True, True, True, False]
    bull, bear = confirmations(np.array([99.5, 99.0, 98.9, 96.9]), e)
    assert bear.tolist() == [False, False, True, True]


def test_confirmations_first_bar_single_1pct_not_enough():
    bull, bear = confirmations(np.array([101.5]), np.array([100.0]))
    assert bull.tolist() == [False] and bear.tolist() == [False]


def test_flips_only_on_state_change_and_after_start():
    bull = np.array([1, 0, 1, 0, 0, 0], bool)
    bear = np.array([0, 0, 0, 1, 1, 0], bool)
    assert flips(bull, bear, start=0).tolist() == [1, 0, 0, -1, 0, 0]
    assert flips(bull, bear, start=1).tolist() == [0, 0, 0, -1, 0, 0]
