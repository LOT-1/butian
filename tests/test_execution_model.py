# coding=utf-8
"""执行口径与成本分项纯逻辑自检。"""
import sys
import unittest

from datetime import date

sys.path.insert(0, "butian2")
from execution_model import apply_execution_caliber, cost_decomposition_report, self_test
from market_state import (MarketState, calendar_status, combined_budget,
                          self_test as state_self_test)
from capacity import self_test as capacity_self_test


class TestExecutionModel(unittest.TestCase):
    def test_caliber_monotonicity(self):
        rows = [
            {"close": 10.0, "next_open": 10.1, "next_close": 10.3, "next_low": 10.0,
             "limit_up_next": 11.0, "limit_price": 10.05},
            {"close": 10.0, "next_open": 11.0, "next_close": 11.0, "next_low": 11.0,
             "limit_up_next": 11.0, "limit_price": 10.5},
            {"close": 10.0, "next_open": 10.2, "next_close": 10.4, "next_low": 10.15,
             "limit_up_next": 11.0, "limit_price": 10.05},
        ]
        a = apply_execution_caliber(rows, "close_next")
        b = apply_execution_caliber(rows, "next_open")
        c = apply_execution_caliber(rows, "limit_price_fill")
        self.assertGreaterEqual(a["fill_rate"], b["fill_rate"])
        self.assertGreaterEqual(b["fill_rate"], c["fill_rate"])
        self.assertLess(c["fill_rate"], b["fill_rate"])
        # 限价成交子集因「只成交更便宜的那一笔」而均值更高，正是成交选择偏差。
        self.assertGreater(c["mean_ret"], b["mean_ret"])

    def test_cost_decomposition(self):
        rep = cost_decomposition_report()
        self.assertAlmostEqual(rep["legacy_round_trip_bp"], 35.4, places=6)
        self.assertAlmostEqual(rep["explicit_round_trip_bp_post_20230828"], 31.2, places=6)
        self.assertAlmostEqual(rep["explicit_round_trip_bp_pre_20230828"], 36.2, places=6)
        self.assertAlmostEqual(rep["legacy_minus_explicit_post_bp"], 4.2, places=4)

    def test_self_test(self):
        self.assertIn("cost", self_test())

    def test_market_state_budget(self):
        out = state_self_test()
        self.assertEqual(out["depressed"]["budget"], 0.0)
        self.assertEqual(out["normal"]["budget"], 1.0)
        cautious = combined_budget(date(2027, 6, 1), MarketState(0.60, -4.0, 0, -5.0))
        self.assertEqual(cautious["tier"], "defensive")
        self.assertEqual(cautious["budget"], 0.3)

    def test_calendar_staleness(self):
        self.assertTrue(calendar_status(date(2028, 1, 1))["review_required"])
        self.assertFalse(calendar_status(date(2027, 3, 1))["review_required"])

    def test_capacity_guard(self):
        out = capacity_self_test()
        self.assertEqual(out["small_capital"]["breaches"], 0)
        self.assertEqual(out["large_order"]["breaches"], 1)


if __name__ == "__main__":
    unittest.main()
