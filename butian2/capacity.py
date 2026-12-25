# coding=utf-8
"""容量与冲击成本粗算（显式假设，不做未经标定的精确声明）。

A 股小资金（约 5 万）单只 6,000–7,500 元通常远低于个股 ADV，冲击可忽略；
但一旦把同一套选股放大到中大盘或提高单只金额，参与率与冲击会先于_alpha_失效。
本模块给出可复算的上界，而不是"容量是多少"的承诺。

模型（平方根冲击，Almgren–Chriss 简化的单日形式）：
    participation = notional / adv
    impact_bp = eta * sigma_daily * sqrt(participation) * 10000
默认 eta=0.5 为常见经验量级，非本仓库标定值；sigma_daily 须由实际日收益给出。
"""
from __future__ import annotations

import argparse
import json
import math


def square_root_impact_bp(notional: float, adv: float, sigma_daily: float,
                          eta: float = 0.5) -> dict:
    if notional <= 0 or adv <= 0 or sigma_daily <= 0 or eta <= 0:
        raise ValueError("notional / adv / sigma_daily / eta 必须为正")
    part = min(notional / adv, 1.0)
    return {
        "participation": part,
        "impact_bp": eta * sigma_daily * math.sqrt(part) * 10000.0,
        "clipped": notional > adv,
    }


def max_notional(adv: float, sigma_daily: float,
                 max_participation: float = 0.05,
                 impact_cap_bp: float = 30.0, eta: float = 0.5) -> float:
    """同时满足参与率上限与冲击上限的单只最大金额。"""
    if adv <= 0 or sigma_daily <= 0 or max_participation <= 0 or impact_cap_bp <= 0:
        raise ValueError("参数必须为正")
    cap_by_part = adv * max_participation
    cap_by_impact = adv * (impact_cap_bp / (eta * sigma_daily * 10000.0)) ** 2
    return min(cap_by_part, cap_by_impact)


def audit_portfolio(rows, max_participation: float = 0.05,
                    impact_cap_bp: float = 30.0, eta: float = 0.5) -> dict:
    """rows: list of dict(notional, adv, sigma_daily, code?)"""
    items, breaches = [], 0
    for r in rows:
        imp = square_root_impact_bp(float(r["notional"]), float(r["adv"]),
                                    float(r["sigma_daily"]), eta)
        cap = max_notional(float(r["adv"]), float(r["sigma_daily"]),
                           max_participation, impact_cap_bp, eta)
        bad = (imp["participation"] > max_participation or imp["impact_bp"] > impact_cap_bp)
        breaches += int(bad)
        items.append({"code": r.get("code", ""), "notional": r["notional"],
                      "participation": round(imp["participation"], 6),
                      "impact_bp": round(imp["impact_bp"], 3),
                      "max_notional": round(cap, 2), "breach": bad})
    return {"n": len(items), "breaches": breaches, "items": items,
            "assumptions": {"eta": eta, "max_participation": max_participation,
                            "impact_cap_bp": impact_cap_bp,
                            "note": "eta 为经验量级，非本仓库标定；仅作容量上界"}}


def self_test() -> dict:
    small = audit_portfolio([{"code": "000001", "notional": 7500, "adv": 5e7,
                              "sigma_daily": 0.02}])
    large = audit_portfolio([{"code": "000002", "notional": 2e7, "adv": 5e7,
                              "sigma_daily": 0.02}])
    assert small["breaches"] == 0 and small["items"][0]["impact_bp"] < 2.0
    assert large["breaches"] == 1 and large["items"][0]["participation"] > 0.05
    assert abs(max_notional(1e8, 0.02, 0.05, 1e9) - 5e6) < 1e-6
    return {"small_capital": small, "large_order": large}


def main() -> int:
    ap = argparse.ArgumentParser(description="容量与冲击成本粗算")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if not args.self_test:
        ap.error("当前仅支持 --self-test；接入实际持仓与 ADV 后开放组合审计")
    print(json.dumps(self_test(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
