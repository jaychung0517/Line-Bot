"""Fixed-principal exit paths use modeled fills and whole-share economics."""
import unittest

from research_backtest.v13_actual_money_return_accounting import (
    ALL_EXIT_IDS,
    TaiwanCostAssumption,
    realized_fixed_principal_trade,
)
from research_backtest.v13_structural_dynamic_r_engine import Entry
from research_backtest.v13_wave_target_then_ema import Bar, replay_fixed_principal


def bar(day, opening, high, low, close, ema=None, **kwargs):
    return Bar(f"2026-10-{day:02d}", opening, high, low, close, ema, ema, **kwargs)


class FixedPrincipalWaveReplayTests(unittest.TestCase):
    def setUp(self):
        self.history = [
            bar(i, 95, high, 90, 95)
            for i, high in enumerate((96, 97, 120, 98, 97, 96, 110, 96, 95, 100), 1)
        ]
        self.entry = Entry(
            signal_close=99, signal_high=100, prior_completed_k_low=94,
            pattern_structural_stop=90, atr14_prior=5,
        )
        self.costs = TaiwanCostAssumption(minimum_order_commission_ntd=20)

    def replay(self, bars, mode="E3_EMA5", principal=500, progress=0):
        return replay_fixed_principal(
            self.entry, self.history, bars, mode=mode, principal_ntd=principal,
            costs=self.costs, tick_size=.1, minimum_progress_R=progress,
        )

    def test_all_variants_use_modeled_entry_and_sized_sell(self):
        stopped = [bar(11, 99, 122, 89, 105)]
        for mode in ALL_EXIT_IDS:
            with self.subTest(mode=mode):
                row = self.replay(stopped, mode=mode)
                expected = realized_fixed_principal_trade(
                    mode=mode, entry_price=99, initial_structure_stop=90,
                    fixed_principal_ntd=500, sell_fill_prices=[90], costs=self.costs,
                )
                self.assertEqual(row["status"], "SIMULATED_EXIT")
                self.assertEqual(row["remaining_shares"], 0)
                self.assertEqual(row["trades"][0]["shares"], expected["shares"])
                self.assertAlmostEqual(row["net_profit_ntd"], expected["net_profit_ntd"])
                self.assertAlmostEqual(row["net_return_pct"], expected["net_return_pct"])
                self.assertAlmostEqual(row["net_R"], expected["realized_net_R"])

    def test_first_open_fill_arms_cost_floor_next_session_and_gap_executes_at_open(self):
        row = self.replay([
            bar(11, 99, 108, 95, 106),
            bar(12, 111, 114, 100, 109),
            bar(13, 101, 105, 98, 102),
        ])
        self.assertEqual(row["exit_date"], "2026-10-13")
        self.assertEqual(row["exit_price"], 101)
        self.assertEqual(row["stop_log"][1]["stop_today"], 90)
        self.assertGreater(row["stop_log"][1]["stop_next"], 110)
        self.assertEqual([fill["shares"] for fill in row["trades"]], [1, 3])
        self.assertLess(row["trades"][-1]["net_profit_ntd"], 0)

    def test_two_targets_same_day_protection_cannot_be_overwritten_by_lower_ema(self):
        row = self.replay([
            bar(11, 99, 121, 96, 115, 105),
            bar(12, 114, 118, 108, 113, 107),
        ])
        self.assertEqual(row["status"], "SIMULATED_EXIT")
        self.assertEqual([fill["shares"] for fill in row["trades"]], [1, 1, 2])
        self.assertEqual([fill["sell_commission_ntd"] for fill in row["trades"]], [20, 20, 20])
        self.assertEqual(row["exit_price"], row["target_provenance"]["E3_cost_breakeven_price"])
        self.assertAlmostEqual(row["net_profit_ntd"],
                               sum(fill["net_profit_ntd"] for fill in row["trades"]))

    def test_censored_partial_and_insufficient_cash_do_not_emit_completed_return(self):
        bars = [bar(11, 99, 111, 95, 108),
                bar(12, 105, 121, 101, 108, unverified_corporate_action=True)]
        censored = self.replay(bars)
        self.assertEqual(censored["status"], "RIGHT_CENSORED")
        self.assertEqual(censored["remaining_shares"], 3)
        self.assertEqual(censored["trades"][0]["shares"], 1)
        self.assertIsNone(censored["net_profit_ntd"])
        self.assertIsNone(censored["net_return_pct"])
        self.assertIsNone(censored["net_R"])
        failed = self.replay(bars, principal=400)
        self.assertEqual(failed["status"], "UNINVESTABLE")
        self.assertEqual(failed["trades"], [])
        self.assertIsNone(failed["net_profit_ntd"])

    def test_time_exit_factors_minimum_commissions_into_progress(self):
        row = self.replay([
            bar(11, 99, 108, 95, 106),
            bar(12, 106, 109, 104, 107),
            bar(13, 107, 109, 104, 108),
            bar(14, 108, 109, 104, 107),
        ], mode="E4_NONE")
        self.assertEqual(row["reason"], "DAY3_CONDITIONAL_NEXT_OPEN")
        self.assertEqual(row["exit_date"], "2026-10-14")
        self.assertLess(row["net_profit_ntd"], 0)
