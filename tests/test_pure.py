"""纯逻辑自检。不联网、不读行情，跑得比泡面快。

只测那些"错了不会报错、只会静静给出错答案"的东西：
分档阈值、字段解析、交易日历的兜底、数据闸的判据。
回测数字不在这里测——那要跑一小时，不是单元测试。

    python tests/test_pure.py
"""
import datetime
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "butian2"))
sys.path.insert(0, os.path.join(ROOT, "butian"))


class TestTier(unittest.TestCase):
    """分档阈值必须和 v20_pick.py 里的一致。

    两处写死是故意的（界面读不到被改坏的阈值只会显示错的仓位），
    但一旦不一致，界面显示 5 只、引擎只买 3 只——这种错没人看得出来。
    """

    def test_thresholds(self):
        import plan21

        self.assertEqual(plan21._tier(0.12)["name"], "强")
        self.assertEqual(plan21._tier(0.10)["max_n"], 5)
        self.assertEqual(plan21._tier(0.10)["per"], 7500)
        self.assertEqual(plan21._tier(0.08)["name"], "中")
        self.assertEqual(plan21._tier(0.08)["per"], 6750)
        self.assertEqual(plan21._tier(0.065)["name"], "弱")
        self.assertEqual(plan21._tier(0.065)["max_n"], 3)
        self.assertEqual(plan21._tier(0.01)["name"], "极弱")
        self.assertEqual(plan21._tier(0.01)["max_n"], 1)

    def test_matches_engine(self):
        """界面档位与引擎档位逐档对齐。"""
        import plan21

        def engine(x):
            if x >= 0.10:
                return "强", 5, 7500.0
            if x >= 0.07:
                return "中", 5, 6750.0
            if x >= 0.06:
                return "弱", 3, 6000.0
            return "极弱", 1, 6000.0

        for x in (0.0, 0.0599, 0.06, 0.0699, 0.07, 0.0999, 0.10, 0.3):
            t = plan21._tier(x)
            self.assertEqual((t["name"], t["max_n"], float(t["per"])), engine(x))


class TestParse(unittest.TestCase):
    """CSV 里空字符串、"nan"、None 都会出现。解析器吞掉它们，别让 NaN 流进仓位。"""

    def test_float(self):
        import plan21

        self.assertEqual(plan21._f("3.5"), 3.5)
        self.assertEqual(plan21._f(""), 0.0)
        self.assertEqual(plan21._f(None), 0.0)
        self.assertEqual(plan21._f("nan"), 0.0)
        self.assertEqual(plan21._f("abc", 7), 7)

    def test_int(self):
        import plan21

        self.assertEqual(plan21._i("300"), 300)
        self.assertEqual(plan21._i("300.0"), 300)
        self.assertEqual(plan21._i(""), 0)


class TestCalendar(unittest.TestCase):
    def test_fallback_is_weekday(self):
        """兜底日历不能给出周末——给了，日期闸就会放行一张不存在的计划。"""
        import trading_day

        d = datetime.date.fromisoformat(trading_day._from_clock())
        self.assertLess(d.weekday(), 5)

    def test_last_closed_shape(self):
        import trading_day

        s = trading_day.last_closed()
        datetime.date.fromisoformat(s)  # 格式不对就抛
        self.assertEqual(len(s), 10)


class TestDataGate(unittest.TestCase):
    def test_empty_raw_fails_closed(self):
        """拿不到数据时必须判"不通过"，不能默认放行。"""
        import data_gate

        old = data_gate.RAW
        data_gate.RAW = os.path.join(HERE, "__no_such_dir__")
        try:
            r = data_gate.check()
            self.assertFalse(r["ok"])
            self.assertEqual(r["total"], 0)
        finally:
            data_gate.RAW = old


if __name__ == "__main__":
    unittest.main(verbosity=2)
