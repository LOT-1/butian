# coding=utf-8
"""v20_pick 风控下单纯逻辑测试（不依赖 quant_store 实盘数据）。"""
import json
import os
import sys
import tempfile

import pandas as pd

B2 = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "butian2")
if B2 not in sys.path:
    sys.path.insert(0, B2)
import v20_pick as vp  # noqa: E402


def _frame(rows):
    return pd.DataFrame(rows, columns=["code", "score", "close", "price_plan"])


def test_size_plan_never_force_one_lot():
    df = _frame([
        {"code": "600001", "score": 90, "close": 80.0, "price_plan": 80.0},  # 7500 买不起 1 手
        {"code": "600002", "score": 85, "close": 25.0, "price_plan": 25.0},  # 300 股 = 7500
        {"code": "600003", "score": 80, "close": 12.0, "price_plan": 12.0},  # 600 股 = 7200
    ])
    plan, dropped = vp.size_plan(df, per=7500.0, avail=10000.0)
    assert list(plan["code"]) == ["600002", "600003"], plan
    assert int(plan["shares"].iloc[0]) == 300
    assert float(plan["amount"].iloc[0]) == 7500.0
    assert float(plan["amount"].sum()) <= 10000.0
    assert all(float(a) <= 7500.0 for a in plan["amount"])
    assert dropped.get("lot_or_budget") == 1


def test_size_plan_respects_avail_and_min_one():
    df = _frame([
        {"code": "600001", "score": 90, "close": 20.0, "price_plan": 20.0},
        {"code": "600002", "score": 85, "close": 20.0, "price_plan": 20.0},
    ])
    # 可用额度 8500，每只预算 7500：第一只 300 股(6000)，第二只 100 股(2000)，合计 8000
    plan, dropped = vp.size_plan(df, per=7500.0, avail=8500.0)
    assert list(plan["code"]) == ["600001", "600002"]
    assert float(plan["amount"].sum()) == 8000.0
    assert all(int(s) >= 100 and int(s) % 100 == 0 for s in plan["shares"])
    assert all(float(a) <= 7500.0 + 1e-9 for a in plan["amount"])
    # 额度降到 7000：第一只 6000，剩 1000 买不起 20 元 1 手，第二只必须剔除
    tight, dropped2 = vp.size_plan(df, per=7500.0, avail=7000.0)
    assert list(tight["code"]) == ["600001"] and dropped2.get("lot_or_budget") == 1
    empty, reason = vp.size_plan(df, per=3000.0, avail=10000.0)
    assert len(empty) == 0 and reason.get("below_min_one") == 2


def test_effective_budget_min_executable():
    n, per, why = vp.effective_budget(5, 7500.0, 0.6)
    assert (n, per, why) == (3, 6000.0, "ok")
    assert n * per <= vp.CAP * 0.6
    n, per, why = vp.effective_budget(5, 6000.0, 0.3)
    assert (n, per, why) == (1, 6000.0, "ok")
    assert vp.effective_budget(1, 7500.0, 0.3)[0] == 0
    assert vp.effective_budget(5, 7500.0, 0.1)[2] == "single_lot_exceeds_budget"
    assert vp.effective_budget(5, 7500.0, 0.0)[0] == 0


def test_market_budget_staleness_fail_closed():
    old = vp.STORE
    try:
        with tempfile.TemporaryDirectory() as td:
            vp.STORE = td
            p = os.path.join(td, "market_state.json")
            good = {"date": "2026-12-25", "turnover_ratio_250": 0.9,
                    "margin_trend_20d": 1.0, "etf_flow_20d": 1,
                    "semi_vs_dividend_60d": 2.0}
            with open(p, "w", encoding="utf-8") as f:
                json.dump(good, f)
            assert vp._market_budget("2026-12-25")["budget"] == 1.0
            stale = vp._market_budget("2026-12-26")
            assert stale["budget"] == 0.0 and stale["tier"] == "stale_state"
            bad = dict(good, review_required=True)
            with open(p, "w", encoding="utf-8") as f:
                json.dump(bad, f)
            assert vp._market_budget("2026-12-25")["budget"] == 0.0
            with open(p, "w", encoding="utf-8") as f:
                json.dump({"date": "2026-12-25"}, f)
            assert vp._market_budget("2026-12-25")["tier"] == "invalid"
    finally:
        vp.STORE = old


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("PASS", name)
