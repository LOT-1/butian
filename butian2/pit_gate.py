# coding=utf-8
r"""PIT 财务门控（Point-In-Time）：用真实披露日期堵住前视偏差。

数据来源：妙想 MCP / 东方财富数据浏览器「定期报告实际披露日期」及配套财务指标，
转录于 research/pit_fundamentals_2025.csv（20 只 × 4 报告期 = 80 行）。
每条记录都有 (period_end, disclosure_date)，仅当 disclosure_date <= 交易日
时才对该交易日可见；报告期结束日不是可见日。

与 quality_gate.py 的关系：
  - quality_gate.py 的东财 F10 是当日快照（point_in_time=false / live_only=true），
    可用于当日买入闸门，但不可用于历史回测；
  - 本模块提供 PIT 视图，对 PIT 表覆盖的标的给出 pit_score / pit_as_of，
    并在 lookahead_audit() 中量化「无视披露日期」带来的前视偏差量级。
  - 覆盖之外的标的仍按 F10 当日快照处理，不得声称全市场 PIT。
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PIT = os.path.join(BASE, "..", "research", "pit_fundamentals_2025.csv")


def norm_code(code):
    s = str(code).strip()
    if s[:2].lower() in ("sh", "sz", "bj"):
        return s[:2].lower() + s[2:].zfill(6)
    if len(s) == 6 and s.isdigit():
        return ("sh" if s[0] == "6" else "sz" if s[0] in "023" else "bj") + s
    return s


def _num(x):
    if x is None or str(x).strip() in ("", "-", "nan", "None"):
        return None
    try:
        v = float(str(x).replace("%", ""))
        return v if math.isfinite(v) else None
    except ValueError:
        return None


def load_pit(path=DEFAULT_PIT):
    if not os.path.exists(path):
        return {}
    out = {}
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            c = norm_code(row["code"])
            rec = {
                "code": c, "period": row["report_period"],
                "period_end": row["period_end"], "disclosure_date": row["disclosure_date"],
                "np_yoy": _num(row.get("net_profit_yoy_pct")),
                "core_yoy": _num(row.get("core_net_profit_yoy_pct")),
                "roe": _num(row.get("roe_pct")),
                "debt": _num(row.get("debt_ratio_pct")),
                "gm": _num(row.get("gross_margin_pct")),
                "source": row.get("source", ""),
            }
            out.setdefault(c, []).append(rec)
    for v in out.values():
        v.sort(key=lambda r: (r["disclosure_date"], r["period_end"]))
    return out


def as_of(table, code, date):
    """严格 PIT：只返回 disclosure_date <= date 的最近一条已披露记录。"""
    recs = table.get(norm_code(code), [])
    eligible = [r for r in recs if r["disclosure_date"] <= str(date)]
    return eligible[-1] if eligible else None


def pit_score(rec):
    """与 quality_gate 同向的 PIT 子集评分；极端同比截断到 [-200, 200]。"""
    if rec is None:
        return None
    clip = lambda v: None if v is None else max(-200.0, min(200.0, v))
    s = 50
    np_y = clip(rec["np_yoy"])
    if np_y is not None:
        s += 15 if np_y > 30 else 8 if np_y > 0 else (-5 if np_y > -20 else -20)
    core = clip(rec["core_yoy"])
    if core is not None:
        s += 8 if core > 0 else -12
    debt = rec["debt"]
    if debt is not None:
        s += -25 if debt > 80 else (-8 if debt > 65 else (6 if debt < 30 else 0))
    roe = rec["roe"]
    if roe is not None:
        s += 10 if roe >= 12 else (-8 if roe < 3 else 0)
    if rec["gm"] is not None and rec["gm"] > 40:
        s += 6
    return int(s)


def lookahead_audit(table, dates, codes):
    """量化「无视披露日期、取全表最新报告期」相对严格 PIT 的分数差。

    正值表示前视让分数被抬高（这会在回测中制造虚假的安全感）。
    """
    diffs = []
    for d in dates:
        for c in codes:
            strict = as_of(table, c, d)
            latest = table.get(norm_code(c), [])[-1] if table.get(norm_code(c)) else None
            if strict is None or latest is None:
                continue
            a, b = pit_score(strict), pit_score(latest)
            if a is not None and b is not None:
                diffs.append(b - a)
    if not diffs:
        return {"n": 0}
    n = len(diffs)
    mu = sum(diffs) / n
    sd = math.sqrt(sum((x - mu) ** 2 for x in diffs) / max(1, n - 1))
    return {
        "n": n, "mean_score_inflation": mu, "t": mu / (sd / math.sqrt(n)) if sd > 0 else None,
        "max_inflation": max(diffs), "min_inflation": min(diffs),
        "share_positive": sum(1 for x in diffs if x > 0) / n,
        "note": "用于说明 F10 快照不可回测；正值=前视抬高分数，负值=前视压低分数，均属信息集错误；不是策略 alpha",
    }


def self_test():
    table = load_pit()
    assert table, "PIT 表为空"
    c = "sh600016"
    before = as_of(table, c, "2026-03-30")
    on_day = as_of(table, c, "2026-03-31")
    assert before is not None and before["period"] == "2025三季报", before
    assert on_day is not None and on_day["period"] == "2025年报", on_day
    # 披露日之前绝不可见年报
    assert as_of(table, c, "2025-12-31")["period"] == "2025三季报"
    assert norm_code("600016") == "sh600016" and norm_code("000001") == "sz000001"
    audit = lookahead_audit(table, ("2025-06-01", "2026-01-01", "2026-04-01"), list(table)[:8])
    assert audit["n"] > 0 and math.isfinite(audit["mean_score_inflation"])
    return {
        "codes": len(table), "rows": sum(len(v) for v in table.values()),
        "before_disclosure": before["period"] if before else None,
        "on_disclosure": on_day["period"] if on_day else None,
        "lookahead_audit": audit,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--as-of", default="")
    ap.add_argument("--code", default="")
    a = ap.parse_args()
    if a.self_test:
        print(json.dumps(self_test(), ensure_ascii=False, indent=2))
        return 0
    if a.as_of and a.code:
        rec = as_of(load_pit(), a.code, a.as_of)
        print(json.dumps({"date": a.as_of, "code": norm_code(a.code),
                          "record": rec, "pit_score": pit_score(rec)},
                         ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
