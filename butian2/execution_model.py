# coding=utf-8
"""执行口径与成本分项审计（把 close-to-close 回测转成可执行收益）。

三套口径
--------
- close_next       : t 日信号、t+1 收盘成交（仅作理论上限，不等于可执行）
- next_open        : t+1 开盘成交；一字板（open_next >= limit_up_next - 0.001）拒单
- limit_price_fill : t+1 限价单；要求未一字板且 low_next <= limit_price 才成交

成本分项
--------
2023-08-28 起 A 股卖出印花税由 10bp 减半至 5bp。
历史回测 rebuild_bt.py 使用 35.4bp/单位换手（0.00102*2 + 0.0005 + 0.001），
其中 0.00102 的分项未独立拆解。本模块给出明确四元组口径，
并在 cost_decomposition_report() 中如实报告与历史口径的差额，
不擅自改写生产回测参数。
"""
from __future__ import annotations

import argparse
import json
import math
from dataclasses import asdict, dataclass

import numpy as np

STAMP_CUT_DATE = "2023-08-28"


@dataclass(frozen=True)
class CostModel:
    commission_bp: float = 3.0     # 单边，万三
    transfer_bp: float = 0.1       # 单边，万0.1（沪市过户，深市现免）
    stamp_bp: float = 5.0          # 仅卖出，2023-08-28 起万五；之前为 10bp
    slippage_bp: float = 10.0      # 单边，0.1%
    min_commission_yuan: float = 5.0

    def round_trip_bp(self, date: str | None = None) -> float:
        stamp = self.stamp_bp
        if date is not None and str(date) < STAMP_CUT_DATE:
            stamp = 10.0
        return 2 * self.commission_bp + 2 * self.transfer_bp + stamp + 2 * self.slippage_bp

    def explicit_cost(self, notional: float, date: str | None = None,
                      is_sell: bool = True) -> float:
        """单笔费用（元），含 5 元最低佣金约束。"""
        comm = max(self.min_commission_yuan, notional * self.commission_bp / 10000.0)
        transfer = notional * self.transfer_bp / 10000.0
        stamp = (notional * (self.stamp_bp if (date is None or str(date) >= STAMP_CUT_DATE)
                             else 10.0) / 10000.0) if is_sell else 0.0
        slip = notional * self.slippage_bp / 10000.0
        return comm + transfer + stamp + slip


LEGACY_ROUND_TRIP_BP = 0.00102 * 2 * 10000 + 0.0005 * 10000 + 0.001 * 10000  # 35.4


def cost_decomposition_report(cm: CostModel | None = None) -> dict:
    cm = cm or CostModel()
    post = cm.round_trip_bp(STAMP_CUT_DATE)
    pre = cm.round_trip_bp("2023-08-27")
    return {
        "components_bp": asdict(cm),
        "explicit_round_trip_bp_post_20230828": post,
        "explicit_round_trip_bp_pre_20230828": pre,
        "legacy_round_trip_bp": LEGACY_ROUND_TRIP_BP,
        "legacy_minus_explicit_post_bp": round(LEGACY_ROUND_TRIP_BP - post, 4),
        "legacy_unexplained_component": "0.00102 双边分项未独立复核；改口径须重算全部历史回测",
        "small_capital_note": "单笔低于约 16667 元时 5 元最低佣金占比超过 3bp，单只金额不宜过低",
    }


def apply_execution_caliber(rows, caliber: str = "next_open",
                            limit_price_col: str = "limit_price",
                            tick: float = 0.001) -> dict:
    """按指定口径计算 t+1 可执行收益与成交率。

    rows 为 dict 列表，每行需含：close, next_open, next_close, next_low, limit_up_next。
    三套口径统一在 t+1 收盘（next_close）卖出，只改变买入价：
      close_next       -> t 日收盘价（理论上限，含不可得的隔夜楔子）
      next_open        -> t+1 开盘价
      limit_price_fill -> min(t+1 开盘价, 限价)，未触价则拒单
    因此三套口径的差值即为「开盘楔子 + 成交选择偏差」的量化估计。
    """
    if caliber not in ("close_next", "next_open", "limit_price_fill"):
        raise ValueError("未知口径: %s" % caliber)
    rets, reasons = [], []
    for row in rows:
        c = float(row["close"])
        o = float(row["next_open"])
        c1 = float(row["next_close"])
        lo = float(row["next_low"])
        lim_up = float(row["limit_up_next"])
        locked = o >= lim_up - tick
        if caliber == "close_next":
            if c1 <= 0 or c <= 0:
                rets.append(math.nan)
                reasons.append("invalid_price")
            else:
                rets.append(c1 / c - 1.0)
                reasons.append("filled")
            continue
        if locked:
            rets.append(math.nan)
            reasons.append("limit_up_locked")
            continue
        if caliber == "next_open":
            if o <= 0:
                rets.append(math.nan)
                reasons.append("invalid_price")
            else:
                rets.append(c1 / o - 1.0)
                reasons.append("filled")
            continue
        lp = float(row.get(limit_price_col, o))
        if lp <= 0:
            rets.append(math.nan)
            reasons.append("invalid_limit_price")
        elif lo > lp:
            rets.append(math.nan)
            reasons.append("limit_not_touched")
        else:
            rets.append(c1 / min(o, lp) - 1.0)
            reasons.append("filled")
    arr = np.asarray(rets, dtype=float)
    n = len(arr)
    filled = np.isfinite(arr)
    counts = {k: reasons.count(k) for k in sorted(set(reasons))}
    return {
        "caliber": caliber,
        "n": n,
        "fill_rate": float(filled.mean()) if n else 0.0,
        "reject_reasons": counts,
        "mean_ret": float(np.nanmean(arr)) if filled.any() else math.nan,
        "median_ret": float(np.nanmedian(arr)) if filled.any() else math.nan,
        "returns": rets,
    }


def self_test() -> dict:
    rows = [
        {"close": 10.0, "next_open": 10.1, "next_close": 10.3, "next_low": 10.0,
         "limit_up_next": 11.0, "limit_price": 10.05},
        {"close": 10.0, "next_open": 11.0, "next_close": 11.0, "next_low": 11.0,
         "limit_up_next": 11.0, "limit_price": 10.5},
        {"close": 10.0, "next_open": 10.2, "next_close": 10.4, "next_low": 10.15,
         "limit_up_next": 11.0, "limit_price": 10.05},
    ]
    out = {c: apply_execution_caliber(rows, c) for c in
           ("close_next", "next_open", "limit_price_fill")}
    assert out["close_next"]["fill_rate"] == 1.0
    assert out["next_open"]["fill_rate"] > out["limit_price_fill"]["fill_rate"]
    assert out["next_open"]["reject_reasons"]["limit_up_locked"] == 1
    assert out["limit_price_fill"]["reject_reasons"]["limit_not_touched"] == 1
    rep = cost_decomposition_report()
    assert abs(rep["legacy_round_trip_bp"] - 35.4) < 1e-9
    assert abs(rep["explicit_round_trip_bp_post_20230828"] - 31.2) < 1e-9
    assert abs(rep["explicit_round_trip_bp_pre_20230828"] - 36.2) < 1e-9
    return {"calibers": {k: {kk: vv for kk, vv in v.items() if kk != "returns"}
                         for k, v in out.items()}, "cost": rep}


def main() -> int:
    ap = argparse.ArgumentParser(description="执行口径与成本分项审计")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.self_test:
        ap.error("当前仅支持 --self-test；接入日线面板后再开放 --csv")
    print(json.dumps(self_test(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
